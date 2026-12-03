"""Writes a set of synthetic invoices: for each, a PDF and a JSON file of its true values and tags."""

import io
import json
import random
from pathlib import Path

from pypdf import PdfReader

from extraction_evals.generate.content import make_spec
from extraction_evals.generate.render import render, scan
from extraction_evals.schema import Truth

# The development set is for writing prompts and the baseline's rules; the test set is only for scoring.
# The unseen set is scored too, but its layouts, labels and locales appear in neither of the others: it
# measures how each method copes with documents it wasn't built for. Name: (seed, count, unseen).
SETS = {"dev": (1001, 24, False), "test": (2002, 120, False), "unseen": (3003, 32, True)}


def generate_set(directory: Path, seed: int, count: int, unseen: bool = False) -> list[Truth]:
    directory.mkdir(parents=True, exist_ok=True)
    # Remove only what this function writes, so a smaller set leaves no stale documents behind.
    for old in [*directory.glob("*.pdf"), *directory.glob("*.json")]:
        old.unlink()
    rng = random.Random(seed)
    truths = []
    for index in range(count):
        name = f"{index + 1:04d}"
        spec = make_spec(rng, index, name, unseen)
        pdf = render(spec)
        # Tagged from the rendered document, not the plan: a long invoice in a compact layout can still fit.
        spec.tags["multipage"] = len(PdfReader(io.BytesIO(pdf)).pages) > 1
        if spec.scanned:
            pdf = scan(pdf, rng, spec.scan_quality)
        (directory / f"{name}.pdf").write_bytes(pdf)
        truth = Truth(document=name, invoice=spec.invoice, tags=spec.tags)
        (directory / f"{name}.json").write_text(json.dumps(truth.model_dump(mode="json"), indent=2) + "\n")
        truths.append(truth)
    return truths


def load_set(directory: Path) -> list[Truth]:
    return [Truth.model_validate_json(p.read_text()) for p in sorted(directory.glob("*.json"))]
