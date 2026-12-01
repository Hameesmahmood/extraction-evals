"""The command line: generate the documents, run the models over them, report the scores.

    python -m extraction_evals generate          # write data/dev and data/test from fixed seeds
    python -m extraction_evals baseline --set dev # score the rules extractor on a set
    python -m extraction_evals run --offline     # extract every document, from cached responses only
    python -m extraction_evals report --offline  # score the runs and write results/

`run` and `report` are built later in the week; until then they say which day they land.
"""

import argparse
from pathlib import Path

DATA = Path("data")
PENDING = {
    "run": (
        "Extract every document with each model and prompt, via the cache and rate limiter.",
        "Wednesday",
    ),
    "report": ("Score the runs against the true values and write the results table.", "Thursday"),
}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="extraction_evals", description=__doc__.splitlines()[0])
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("generate", help="Write the synthetic invoices and their true values from fixed seeds.")
    baseline = commands.add_parser("baseline", help="Score the non-LLM rules extractor on a document set.")
    baseline.add_argument("--set", choices=("dev", "test", "unseen"), default="dev", dest="document_set")
    for name, (help_text, _) in PENDING.items():
        command = commands.add_parser(name, help=help_text, description=help_text)
        command.add_argument("--offline", action="store_true", help="cached responses only; fail on a miss")
    return root


def generate() -> int:
    from extraction_evals.generate import SETS, generate_set

    for name, (seed, count, unseen) in SETS.items():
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


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "generate":
        return generate()
    if args.command == "baseline":
        return baseline(args.document_set)
    _, day = PENDING[args.command]
    print(f"'{args.command}' isn't built yet; it lands on {day} (see docs/IMPLEMENTATION_PLAN.md).")
    return 2
