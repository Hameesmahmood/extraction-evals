#!/usr/bin/env python3
"""Draws the headline from results/summary.json: field accuracy on the test and unseen sets for the
rules baseline and each model (prompt v2), with the cost per 1,000 invoices beside each row.

    python3 tools/chart.py

Writes docs/results-light.svg and docs/results-dark.svg for the README. No dependencies.
"""

import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

THEMES = {
    "light": {
        "surface": "#fcfcfb",
        "ink": "#0b0b0b",
        "ink2": "#52514e",
        "muted": "#898781",
        "grid": "#e1e0d9",
        "axis": "#c3c2b7",
        "test": "#257de0",
        "unseen": "#f47230",
    },
    "dark": {
        "surface": "#1a1a19",
        "ink": "#f0efec",
        "ink2": "#c3c2b7",
        "muted": "#898781",
        "grid": "#2c2c2a",
        "axis": "#383835",
        "test": "#338ced",
        "unseen": "#e76624",
    },
}
ROWS = (  # (summary run name stem, label, cost label override)
    ("baseline", "Rules, no LLM", "$0"),
    ("gemini-v2-pdf", "Gemini 3.5 Flash-Lite", "free tier"),
    ("haiku-v2-pdf", "Claude Haiku 5.5", None),
    ("sonnet-v2-pdf", "Claude Sonnet 5.5", None),
    ("opus-v2-pdf", "Claude Opus 5.5", None),
)
W, H = 820, 400
LEFT, PLOT_RIGHT, TOP, ROW_H = 190, 640, 146, 44
LOW, HIGH = 0.30, 1.00
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'
TABULAR = 'style="font-variant-numeric: tabular-nums"'


def draw(runs: dict, t: dict) -> str:
    def x(v: float) -> float:
        return LEFT + (v - LOW) / (HIGH - LOW) * (PLOT_RIGHT - LEFT)

    rules_test, rules_unseen = runs["test-baseline"]["field_accuracy"], runs["unseen-baseline"]["field_accuracy"]
    models = [
        runs[f"{s}-{stem}"]["field_accuracy"]
        for stem, _, _ in ROWS[1:]
        for s in ("test", "unseen")
        if f"{s}-{stem}" in runs
    ]
    title = f"On invoices it wasn't built for, the rules fall to {rules_unseen:.0%}; every model stays near 100%"
    sub = (
        "Share of fields extracted correctly, prompt v2. Test: 120 invoices like the development set. Unseen: 32 with",
        "layouts, labels and number formats neither other set uses. Cost per 1,000 unseen invoices.",
    )
    desc = (
        "Rules: " + f"{rules_test:.1%} on test, {rules_unseen:.1%} on unseen. Models: from {min(models):.1%} to "
        f"{max(models):.1%} on both sets."
    )
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family=\'{FONT}\' role="img" aria-labelledby="title desc">',
        f'<title id="title">{escape(title)}</title><desc id="desc">{escape(desc)}</desc>',
        f'<rect width="{W}" height="{H}" rx="8" fill="{t["surface"]}"/>',
        f'<text x="32" y="36" font-size="17" font-weight="600" fill="{t["ink"]}">{escape(title)}</text>',
    ]
    for i, line in enumerate(sub):
        out.append(f'<text x="32" y="{60 + 18 * i}" font-size="13" fill="{t["ink2"]}">{escape(line)}</text>')
    bottom = TOP + ROW_H * len(ROWS)
    for v in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        out.append(f'<line x1="{x(v):.1f}" y1="{TOP - 8}" x2="{x(v):.1f}" y2="{bottom - 10}" stroke="{t["grid"]}"/>')
        out.append(
            f'<text x="{x(v):.1f}" y="{bottom + 8}" font-size="11" fill="{t["muted"]}" text-anchor="middle" '
            f"{TABULAR}>{v:.0%}</text>"
        )
    out.append(
        f'<text x="{PLOT_RIGHT + 30}" y="{TOP - 14}" font-size="11" fill="{t["muted"]}">cost / 1,000 unseen</text>'
    )
    # Legend.
    for j, (key, label) in enumerate((("test", "test set"), ("unseen", "unseen set"))):
        lx = LEFT + j * 110
        out.append(f'<circle cx="{lx}" cy="{TOP - 30}" r="5" fill="{t[key]}"/>')
        out.append(f'<text x="{lx + 10}" y="{TOP - 26}" font-size="12" fill="{t["ink2"]}">{label}</text>')
    for i, (stem, label, cost_label) in enumerate(ROWS):
        y = TOP + ROW_H * i + ROW_H / 2 - 10
        out.append(
            f'<text x="{LEFT - 16}" y="{y + 4:.1f}" font-size="12.5" fill="{t["ink"]}" text-anchor="end">'
            f"{escape(label)}</text>"
        )
        cost = cost_label
        # Costs from the unseen set, where every model ran, so the column compares like with like.
        if cost is None and f"unseen-{stem}" in runs:
            cost = f"${runs[f'unseen-{stem}']['cost_per_1000']:.2f}"
        for key, dy in (("test", -6), ("unseen", 6)):
            run = runs.get(f"{key}-{stem}")
            if run is None:
                out.append(
                    f'<text x="{x(1.0) - 10:.1f}" y="{y + dy + 4:.1f}" font-size="10.5" fill="{t["muted"]}" '
                    f'text-anchor="end">not run on {key} (budget)</text>'
                )
                continue
            v = run["field_accuracy"]
            out.append(
                f'<circle cx="{x(v):.1f}" cy="{y + dy:.1f}" r="5" fill="{t[key]}" stroke="{t["surface"]}" '
                f'stroke-width="2"><title>{escape(label)}, {key}: {v:.1%}</title></circle>'
            )
            if stem == "gemini-v2-pdf" and key == "test":  # one note for the whole cluster, not a label per dot
                out.append(
                    f'<text x="{x(min(models)) - 14:.1f}" y="{y + 10:.1f}" font-size="11" fill="{t["ink2"]}" '
                    f'text-anchor="end" {TABULAR}>every model: {min(models):.1%} to {max(models):.0%}</text>'
                )
            if stem == "baseline":  # the only row whose dots sit apart enough to label
                out.append(
                    f'<text x="{x(v) + 10:.1f}" y="{y + dy + 4:.1f}" font-size="11" fill="{t["ink2"]}" '
                    f"{TABULAR}>{v:.1%}</text>"
                )
            if cost is None and "cost_per_1000" in run:
                cost = f"${run['cost_per_1000']:.2f}"
        out.append(
            f'<text x="{PLOT_RIGHT + 30}" y="{y + 4:.1f}" font-size="12.5" fill="{t["ink"]}" {TABULAR}>'
            f"{escape(cost or '-')}</text>"
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main() -> None:
    runs = json.loads((ROOT / "results" / "summary.json").read_text())["runs"]
    for name, theme in THEMES.items():
        target = ROOT / "docs" / f"results-{name}.svg"
        target.write_text(draw(runs, theme))
        print(f"wrote {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
