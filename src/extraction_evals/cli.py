"""The command line: generate the documents, run the models over them, report the scores.

python -m extraction_evals generate                       # write data/dev, data/test, data/unseen
python -m extraction_evals baseline --set test             # score the rules extractor on a set
python -m extraction_evals run --model haiku --set dev --dry-run   # what a run would cost
python -m extraction_evals run --model haiku --set dev     # run it (cache first; refuses past the budget)
python -m extraction_evals run --model haiku --set dev --offline   # from cached responses only
python -m extraction_evals report --offline               # score the runs and write results/

"""

import argparse
import asyncio
from pathlib import Path

DATA = Path("data")
SETS = ("dev", "test", "unseen")
BUDGET = 5.00  # US dollars for the whole project, checked against everything already spent
# Requests and input tokens a minute. Conservative until each account's real limits are known.
LIMITS = {"claude": (40, 40_000), "gemini": (8, 200_000)}
KEY_NAMES = {"claude": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}


def parser() -> argparse.ArgumentParser:
    from extraction_evals.providers import MODELS

    root = argparse.ArgumentParser(prog="extraction_evals", description=__doc__.splitlines()[0])
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("generate", help="Write the synthetic invoices and their true values from fixed seeds.")
    baseline = commands.add_parser("baseline", help="Score the non-LLM rules extractor on a document set.")
    baseline.add_argument("--set", choices=SETS, default="dev", dest="document_set")

    run = commands.add_parser("run", help="Extract every document with one model and prompt, cache first.")
    run.add_argument("--model", choices=sorted(MODELS), default="haiku")
    run.add_argument("--prompt", default="v1", help="a file in prompts/, without .md")
    run.add_argument("--set", choices=SETS, default="dev", dest="document_set")
    run.add_argument("--mode", choices=("pdf", "text"), default="pdf", help="send the PDF, or only its text layer")
    run.add_argument("--unstructured", action="store_true", help="ask for JSON in the prompt, without a schema")
    run.add_argument("--offline", action="store_true", help="cached responses only; fail on a miss")
    run.add_argument("--dry-run", action="store_true", help="count tokens and estimate the cost, then stop")
    run.add_argument("--budget", type=float, default=BUDGET, help="refuse if total spend would pass this (USD)")
    run.add_argument("--concurrency", type=int, default=4)
    run.add_argument("--cache-dir", type=Path, default=Path("cache"), help="read and write responses here")
    run.add_argument("--tag", default="", help="a suffix for the manifest, to tell repeat runs apart")
    run.add_argument("--rpm", type=float, help="override the requests-a-minute limit")
    run.add_argument("--tpm", type=float, help="override the input-tokens-a-minute limit")

    report = commands.add_parser("report", help="Score every finished run from the cache and write results/.")
    report.add_argument("--offline", action="store_true", help="accepted for symmetry: the report never calls an API")
    report.add_argument("--check", action="store_true", help="fail if results/ differs from what the cache rebuilds")
    return root


def generate() -> int:
    from extraction_evals.generate import SETS as SET_SPECS
    from extraction_evals.generate import generate_set

    for name, (seed, count, unseen) in SET_SPECS.items():
        truths = generate_set(DATA / name, seed, count, unseen)
        scanned = sum(t.tags["scanned"] for t in truths)
        pages = sum(t.tags["multipage"] for t in truths)
        print(f"{name}: {count} invoices in {DATA / name} ({scanned} scanned, {pages} multi-page)")
    return 0


def baseline(document_set: str) -> int:
    from extraction_evals.baseline import extract
    from extraction_evals.generate import load_set
    from extraction_evals.score import accuracy, bootstrap, by_tag, item_f1, per_field, score_document

    directory = DATA / document_set
    truths = load_set(directory)
    if not truths:
        print(f"No documents in {directory}: run `python -m extraction_evals generate` first.")
        return 1
    scores = [
        score_document(t.document, t.invoice, extract((directory / f"{t.document}.pdf").read_bytes())) for t in truths
    ]
    low, high = bootstrap(scores)
    tags = by_tag(scores, {t.document: t.tags for t in truths})
    print(f"Baseline on {document_set} ({len(truths)} invoices)")
    print(f"  field accuracy  {accuracy(scores):.1%}  (95% CI {low:.1%} to {high:.1%})")
    print(f"  line items F1   {item_f1(scores)[2]:.1%}")
    print(f"  documents exact {sum(s.exact for s in scores) / len(scores):.1%}")
    print("  by field        " + ", ".join(f"{k} {v:.0%}" for k, v in per_field(scores).items()))
    print("  scanned         " + ", ".join(f"{k} {v:.0%}" for k, v in tags["scanned"].items()))
    print("  by layout       " + ", ".join(f"{k} {v:.0%}" for k, v in tags["layout"].items()))
    return 0


def make_provider(name: str):
    if name == "claude":
        from extraction_evals.providers.claude import ClaudeProvider

        return ClaudeProvider()
    from extraction_evals.providers.gemini import GeminiProvider

    return GeminiProvider()


async def estimate(spec, requests, provider, cache, truths, concurrency: int = 4) -> tuple[int, int]:
    """Input tokens counted by the provider (free); output guessed from earlier calls, or from line items."""
    from extraction_evals.limiter import RetryPolicy, with_retries

    slots = asyncio.Semaphore(concurrency)

    async def count(request):
        # Counting is free but goes through the same API, so it gets the same retries as a real call.
        async with slots:
            return await with_retries(lambda: provider.count_input_tokens(spec.model, request), RetryPolicy()) or 0

    input_tokens = sum(await asyncio.gather(*(count(r) for r in requests)))
    earlier = [o for name, _, o in cache.all_usage() if name == spec.model.name]
    if earlier:
        output_tokens = round(sum(earlier) / len(earlier) * 1.2) * len(requests)
    else:
        items = {t.document: len(t.invoice.line_items) for t in truths}
        per_doc = [300 + 60 * items[r.document] for r in requests]
        output_tokens = sum(per_doc) * (2 if spec.model.name == "opus" else 1)  # Opus can't turn thinking off
    return input_tokens, output_tokens


def run(args) -> int:
    from extraction_evals.cache import Cache, cache_key
    from extraction_evals.costs import cost, load_prices, spent
    from extraction_evals.env import has_key, load_env
    from extraction_evals.generate import load_set
    from extraction_evals.limiter import RateLimiter, RetryPolicy
    from extraction_evals.providers import MODELS
    from extraction_evals.run import RunSpec, build_requests, execute, write_manifest

    load_env()
    model = MODELS[args.model]
    spec = RunSpec(model, args.prompt, args.document_set, args.mode, structured=not args.unstructured, tag=args.tag)
    directory = DATA / args.document_set
    requests = build_requests(spec, directory)
    truths = load_set(directory)
    if not requests:
        print(f"No documents in {directory}: run `python -m extraction_evals generate` first.")
        return 1
    # Responses go to --cache-dir; spend is always counted over the whole cache tree, repeats included.
    cache, ledger, prices = Cache(args.cache_dir), Cache(), load_prices()
    missing = [r for r in requests if cache.get(model, cache_key(model, r)) is None]
    provider = None
    if missing and not args.offline:
        key_name = KEY_NAMES[model.provider]
        if not has_key(key_name):
            print(f"{len(missing)} of {len(requests)} calls aren't cached, and {key_name} isn't set in .env.")
            return 1
        provider = make_provider(model.provider)
        input_tokens, output_tokens = asyncio.run(estimate(spec, missing, provider, cache, truths))
        expected, so_far = cost(prices, model.name, input_tokens, output_tokens), spent(ledger, prices)
        print(
            f"{spec.name}: {len(missing)} of {len(requests)} calls to make, about {input_tokens:,} input and "
            f"{output_tokens:,} output tokens: ${expected:.2f}. Spent so far: ${so_far:.2f} of ${args.budget:.2f}."
        )
        if args.dry_run:
            return 0
        if so_far + expected > args.budget:
            print(
                f"Refusing: this would take total spend to about ${so_far + expected:.2f}, past the "
                f"${args.budget:.2f} budget."
            )
            return 1
    elif args.dry_run:
        print(f"{spec.name}: all {len(requests)} calls are cached; nothing to spend.")
        return 0

    if provider is not None:
        # A fresh client for the real calls: the estimate ran in its own event loop, and its pooled
        # connections die with that loop. Reusing them cost one spurious retry per connection.
        provider = make_provider(model.provider)
    rpm, tpm = LIMITS[model.provider]
    limiter = RateLimiter(args.rpm or rpm, args.tpm or tpm)
    results = asyncio.run(
        execute(
            spec, requests, provider, cache, limiter, RetryPolicy(), offline=args.offline, concurrency=args.concurrency
        )
    )
    summarise(spec, results, truths, prices)
    failed = [r for r in results if r.response is None]
    for r in failed:
        print(f"  not done        {r.document}: {r.error}")
    if failed:
        # A manifest describes a finished run; rerunning picks up where this one stopped, from the cache.
        print(f"  no manifest written: {len(failed)} documents not done")
        return 1
    print(f"  manifest        {write_manifest(spec, results, cache_dir=args.cache_dir)}")
    return 0


def summarise(spec, results, truths, prices) -> None:
    from extraction_evals.costs import cost
    from extraction_evals.run import percentile
    from extraction_evals.score import accuracy, bootstrap, item_f1, score_document

    by_doc = {t.document: t for t in truths}
    done = [r for r in results if r.response is not None]
    scores = [score_document(r.document, by_doc[r.document].invoice, r.response.data) for r in done]
    print(f"{spec.name}: {len(done)} of {len(results)} documents ({sum(not r.cached for r in done)} new calls)")
    if not done:
        return
    low, high = bootstrap(scores)
    total = sum(cost(prices, spec.model.name, r.response.input_tokens, r.response.output_tokens) for r in done)
    latencies = [r.response.latency_s for r in done]
    print(f"  field accuracy  {accuracy(scores):.1%}  (95% CI {low:.1%} to {high:.1%})")
    print(f"  line items F1   {item_f1(scores)[2]:.1%}")
    print(f"  unusable        {sum(r.response.data is None for r in done)}")
    print(f"  cost            ${total:.4f} (${total / len(done) * 1000:.2f} per 1,000 documents)")
    p50, p95 = percentile(latencies, 0.5), percentile(latencies, 0.95)
    print(f"  latency         p50 {p50:.2f} s, p95 {p95:.2f} s (successful calls; waits before retries not included)")
    new_calls = [r for r in results if not r.cached]
    if new_calls:
        kinds = {k: sum((r.retries or {}).get(k, 0) for r in new_calls) for k in ("rate_limited", "transient")}
        print(f"  retries         {kinds['rate_limited']} after a 429, {kinds['transient']} after a 5xx or timeout")


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "generate":
        return generate()
    if args.command == "baseline":
        return baseline(args.document_set)
    if args.command == "run":
        return run(args)
    from extraction_evals.report import write

    return write(check=args.check)
