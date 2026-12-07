"""Rebuilds every result from the committed cache, with no API key, and writes results/.

Each finished run has a manifest (results/runs/*.json) naming a cache entry per document. The report
scores those entries against the true values, adds the rules baseline, the paired comparisons and the
switched-off experiments, and writes results/summary.json and results/tables.md. Everything is
deterministic (fixed bootstrap seeds, sorted output), so `--check` can demand byte-identical files.
"""

import json
from pathlib import Path

from extraction_evals.baseline import extract
from extraction_evals.cache import Cache
from extraction_evals.costs import cost, load_prices
from extraction_evals.generate import load_set
from extraction_evals.providers import MODELS
from extraction_evals.run import percentile
from extraction_evals.score import (
    Options,
    accuracy,
    bootstrap,
    by_tag,
    item_f1,
    paired_difference,
    per_field,
    score_document,
)

RESULTS = Path("results")
DATA = Path("data")
BREAKDOWN_TAGS = ("scan_quality", "discount", "deposit", "ship_to", "multipage", "layout", "ambiguous_date")


def _r(x: float, digits: int = 4) -> float:
    return round(x, digits)


def load_runs(cache: Cache) -> dict[str, dict]:
    """Every finished run: its manifest plus each document's cached response."""
    runs = {}
    for path in sorted((RESULTS / "runs").glob("*.json")):
        manifest = json.loads(path.read_text())
        model = MODELS[manifest["model"]]
        model_cache = cache if not manifest.get("cache_dir") else Cache(Path(manifest["cache_dir"]))
        responses = {doc: model_cache.get(model, key) for doc, key in manifest["documents"].items()}
        if any(r is None for r in responses.values()):
            print(f"skipping {path.stem}: some responses aren't in the cache")
            continue
        runs[path.stem] = {**manifest, "responses": responses}
    return runs


def summarise(
    name: str,
    truths,
    predictions: dict,
    costs: list[float] | None,
    latencies: list[float] | None,
    unusable: int | None,
    options: Options | None = None,
) -> tuple[dict, list]:
    options = options or Options()
    scores = [score_document(t.document, t.invoice, predictions[t.document], options) for t in truths]
    low, high = bootstrap(scores)
    precision, recall, f1 = item_f1(scores)
    scored = sum(s.scored for s in scores)
    errors = scored - sum(s.correct for s in scores)
    row = {
        "run": name,
        "documents": len(scores),
        "fields_scored": scored,
        "field_errors": errors,
        # A bootstrap interval collapses to nothing at 100%. With no errors, the rule of three gives the
        # 95% upper bound on the error rate instead: 3 / fields scored.
        "error_rate_upper_95": _r(3 / scored) if errors == 0 and scored else None,
        "field_accuracy": _r(accuracy(scores)),
        "ci_low": _r(low),
        "ci_high": _r(high),
        "items_f1": _r(f1),
        "items_precision": _r(precision),
        "items_recall": _r(recall),
        "documents_exact": _r(sum(s.exact for s in scores) / len(scores)),
        "per_field": {k: _r(v) for k, v in per_field(scores).items()},
        "by_tag": {
            k: {v: _r(a) for v, a in vals.items()}
            for k, vals in by_tag(scores, {t.document: t.tags for t in truths}).items()
            if k in BREAKDOWN_TAGS
        },
    }
    if costs is not None:
        row["cost_per_1000"] = _r(sum(costs) / len(costs) * 1000, 3)
        row["latency_p50_s"] = _r(percentile(latencies, 0.5), 2)
        row["latency_p95_s"] = _r(percentile(latencies, 0.95), 2)
        row["unusable"] = unusable
    return row, scores


def build() -> dict:
    cache, prices = Cache(), load_prices()
    runs = load_runs(cache)
    truths = {name: load_set(DATA / name) for name in ("dev", "test", "unseen")}
    rows, scores = {}, {}

    for name, run in runs.items():
        set_truths = truths[run["set"]]
        if set(run["responses"]) != {t.document for t in set_truths}:
            continue  # an unfinished run never reaches the results
        responses = run["responses"]
        predictions = {doc: r.data for doc, r in responses.items()}
        costs = [cost(prices, run["model"], r.input_tokens, r.output_tokens) for r in responses.values()]
        latencies = [r.latency_s for r in responses.values()]
        unusable = sum(r.data is None for r in responses.values())
        row, doc_scores = summarise(name, set_truths, predictions, costs, latencies, unusable)
        row.update(
            {
                "set": run["set"],
                "model": run["model"],
                "model_id": run["model_id"],
                "prompt": run["prompt"],
                "mode": run["mode"],
                "structured": run["structured"],
            }
        )
        rows[name], scores[name] = row, doc_scores

    for set_name in ("test", "unseen"):
        set_truths = truths[set_name]
        predictions = {t.document: extract((DATA / set_name / f"{t.document}.pdf").read_bytes()) for t in set_truths}
        row, doc_scores = summarise(f"{set_name}-baseline", set_truths, predictions, None, None, None)
        row.update(
            {
                "set": set_name,
                "model": "baseline",
                "model_id": "rules",
                "prompt": "-",
                "mode": "text",
                "structured": True,
                "cost_per_1000": 0.0,
            }
        )
        rows[row["run"]], scores[row["run"]] = row, doc_scores

    return {"runs": rows, "comparisons": comparisons(scores), "experiments": experiments(runs, truths, scores)}


def _pair(scores: dict, a: str, b: str) -> dict | None:
    if a not in scores or b not in scores:
        return None
    diff, low, high = paired_difference(scores[a], scores[b])
    return {
        "a": a,
        "b": b,
        "difference": _r(diff),
        "ci_low": _r(low),
        "ci_high": _r(high),
        "clear": low > 0 or high < 0,
    }


def comparisons(scores: dict) -> list[dict]:
    """B minus A, paired on the same documents: prompts, models, and each model against the rules."""
    pairs = [("test-haiku-v1-pdf", "test-haiku-v2-pdf"), ("test-gemini-v1-pdf", "test-gemini-v2-pdf")]
    for model in ("haiku", "gemini", "sonnet", "opus"):
        pairs.append(("test-baseline", f"test-{model}-v2-pdf"))
        pairs.append(("unseen-baseline", f"unseen-{model}-v2-pdf"))
    for a, b in (("haiku", "sonnet"), ("haiku", "gemini"), ("haiku", "opus"), ("sonnet", "opus")):
        pairs.append((f"test-{a}-v2-pdf", f"test-{b}-v2-pdf"))
        pairs.append((f"unseen-{a}-v2-pdf", f"unseen-{b}-v2-pdf"))
    return [p for p in (_pair(scores, a, b) for a, b in pairs) if p]


def experiments(runs: dict, truths: dict, scores: dict) -> dict:
    out = {}
    base = runs.get("test-haiku-v2-pdf")
    if base:
        test_truths = truths["test"]
        predictions = {d: r.data for d, r in base["responses"].items()}
        # Normalisation off: the same answers compared as raw strings.
        raw, _ = summarise("raw", test_truths, predictions, None, None, None, Options(normalise=False))
        out["normalisation_off"] = {"with": _r(accuracy(scores["test-haiku-v2-pdf"])), "without": raw["field_accuracy"]}
        # Abstention: a model that invents a value wherever the truth is null, scored both ways.
        invented = {}
        for t in test_truths:
            answer = dict(predictions[t.document] or {})
            if t.invoice.due_date is None:
                answer["due_date"] = "2026-12-31"
            if t.invoice.tax is None:
                answer["tax"] = 0.01
            invented[t.document] = answer
        strict, _ = summarise("inventing", test_truths, invented, None, None, None)
        lenient, _ = summarise("inventing", test_truths, invented, None, None, None, Options(score_absent=False))
        honest_lenient, _ = summarise("honest", test_truths, predictions, None, None, None, Options(score_absent=False))
        out["absent_fields"] = {
            "honest_scored": _r(accuracy(scores["test-haiku-v2-pdf"])),
            "inventing_scored": strict["field_accuracy"],
            "honest_skipped": honest_lenient["field_accuracy"],
            "inventing_skipped": lenient["field_accuracy"],
        }
    unstructured = runs.get("test-haiku-v2-pdf-unstructured")
    if base and unstructured:
        out["structured_output_off"] = {
            "unusable_with": sum(r.data is None for r in base["responses"].values()),
            "unusable_without": sum(r.data is None for r in unstructured["responses"].values()),
            "accuracy_with": _r(accuracy(scores["test-haiku-v2-pdf"])),
            "accuracy_without": _r(accuracy(scores["test-haiku-v2-pdf-unstructured"])),
            "problems": sorted({r.problem for r in unstructured["responses"].values() if r.problem}),
        }
    # Cache off: the same configuration called live several times. Every pair is compared.
    repeats = [runs[name] for name in sorted(runs) if name.startswith("dev-haiku-v2-pdf-repeat")]
    if len(repeats) >= 2:
        fields = (
            "invoice_number",
            "invoice_date",
            "due_date",
            "vendor_name",
            "customer_name",
            "currency",
            "subtotal",
            "tax",
            "total",
            "line_items",
        )
        pairs = []
        for x in range(len(repeats)):
            for y in range(x + 1, len(repeats)):
                a, b = repeats[x]["responses"], repeats[y]["responses"]
                pairs.append(
                    {
                        "runs": [x + 1, y + 1],
                        "replies_differing": sum(1 for d in a if a[d].raw != b[d].raw),
                        "fields_differing": sum(
                            1 for d in a for f in fields if (a[d].data or {}).get(f) != (b[d].data or {}).get(f)
                        ),
                    }
                )
        out["cache_off"] = {"runs": len(repeats), "documents": len(repeats[0]["responses"]), "pairs": pairs}
    return out


def tables(summary: dict) -> str:
    rows = summary["runs"]
    lines = []
    for set_name, title in (
        ("test", "Test set (120 invoices)"),
        ("unseen", "Unseen set (32 invoices)"),
        ("dev", "Development set (24 invoices)"),
    ):
        chosen = [r for r in rows.values() if r["set"] == set_name]
        if not chosen:
            continue
        chosen.sort(key=lambda r: (r["model"] != "baseline", r["run"]))
        lines += [
            f"## {title}",
            "",
            "| Run | Field accuracy (95% CI) | Line items F1 | Exact documents | Unusable | Cost per 1,000 "
            "| p50 / p95 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for r in chosen:
            if r["field_errors"] == 0:
                accuracy_cell = (
                    f"100.0% (no errors in {r['fields_scored']:,} fields; "
                    f"error rate under {r['error_rate_upper_95']:.1%} at 95%)"
                )
            else:
                accuracy_cell = f"{r['field_accuracy']:.1%} ({r['ci_low']:.1%} to {r['ci_high']:.1%})"
            latency = f"{r['latency_p50_s']:.2f} s / {r['latency_p95_s']:.2f} s" if "latency_p50_s" in r else "-"
            unusable = r.get("unusable", "-")
            lines.append(
                f"| {r['run']} | {accuracy_cell} | "
                f"{r['items_f1']:.1%} | {r['documents_exact']:.1%} | {unusable} | "
                f"${r['cost_per_1000']:.2f} | {latency} |"
            )
        lines.append("")
    if summary["comparisons"]:
        lines += [
            "## Paired differences (B minus A, same documents)",
            "",
            "| A | B | Difference | 95% CI | Clear? |",
            "| --- | --- | --- | --- | --- |",
        ]
        for c in summary["comparisons"]:
            if c["difference"] == c["ci_low"] == c["ci_high"] == 0:
                lines.append(f"| {c['a']} | {c['b']} | 0 | both perfect: nothing to compare | no |")
                continue
            lines.append(
                f"| {c['a']} | {c['b']} | {c['difference']:+.1%} | {c['ci_low']:+.1%} to {c['ci_high']:+.1%} | "
                f"{'yes' if c['clear'] else 'no'} |"
            )
        lines.append("")
    if summary["experiments"]:
        lines += [
            "## Experiments",
            "",
            "```json",
            json.dumps(summary["experiments"], indent=2, sort_keys=True),
            "```",
            "",
        ]
    return "\n".join(lines)


def write(check: bool = False) -> int:
    summary = build()
    files = {
        RESULTS / "summary.json": json.dumps(summary, indent=2, sort_keys=True) + "\n",
        RESULTS / "tables.md": "# Results tables\n\nRebuilt by `python -m extraction_evals report`.\n\n"
        + tables(summary),
    }
    if check:
        stale = [str(p) for p, text in files.items() if not p.exists() or p.read_text() != text]
        for p in stale:
            print(f"{p} doesn't match what the cache rebuilds")
        return 1 if stale else 0
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        print(f"wrote {path}")
    return 0
