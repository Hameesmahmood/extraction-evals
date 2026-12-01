"""Scores extracted fields against the true values, and summarises scores with confidence intervals.

A prediction is a plain dict, as a model or the baseline returned it, not a validated Invoice: a model
can return "4 March 2026" or "$1,234.50", and normalisation decides whether that's right. Two
switches exist only for the experiments that show why they matter: `normalise=False` compares raw
strings, and `score_absent=False` skips fields whose true value is null (so invented values go
unpunished).
"""

import random
import re
import string
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from extraction_evals.schema import HEADER_FIELDS, Invoice

INVALID = object()  # a value present but unreadable: never equal to anything
_PUNCTUATION = str.maketrans("", "", string.punctuation)
_SYMBOLS = {"€": "EUR", "£": "GBP"}  # "$" is left alone: it could be USD or CAD


def norm_text(value) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).translate(_PUNCTUATION).casefold().split())
    return text or None


def norm_id(value) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", "", str(value)).upper().lstrip("#")
    return text or None


def norm_currency(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return _SYMBOLS.get(text, text.upper()) or None


_DATE_FORMATS = ("%Y-%m-%d", "%d %B %Y", "%B %d, %Y", "%d %b %Y", "%b %d, %Y", "%d-%b-%Y")


def norm_date(value):
    """ISO and spelled-out-month dates only: 04/03/2026 is ambiguous, so it can't be judged right."""
    if value is None:
        return None
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return INVALID


def norm_money(value):
    """A number, or a string like "1,234.50", "1.234,50 €" or "$1 234.50", as a decimal to the cent."""
    if value is None:
        return None
    if isinstance(value, bool):
        return INVALID
    if isinstance(value, int | float | Decimal):
        return Decimal(str(value)).quantize(Decimal("0.01"))
    text = re.sub(r"[^\d.,\-]", "", str(value))
    if not text:
        return None if not str(value).strip() else INVALID
    # The last separator is the decimal point if two digits or fewer follow it; the others group thousands.
    last = max(text.rfind("."), text.rfind(","))
    if last >= 0 and len(text) - last - 1 <= 2:
        text = re.sub(r"[.,]", "", text[:last]) + "." + text[last + 1 :]
    else:
        text = re.sub(r"[.,]", "", text)
    try:
        return Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        return INVALID


NORMALISERS = {
    "invoice_number": norm_id,
    "invoice_date": norm_date,
    "due_date": norm_date,
    "vendor_name": norm_text,
    "customer_name": norm_text,
    "currency": norm_currency,
    "subtotal": norm_money,
    "tax": norm_money,
    "total": norm_money,
}


@dataclass(frozen=True)
class Options:
    normalise: bool = True
    score_absent: bool = True


def _raw(value) -> str | None:
    return None if value is None else str(value)


def field_correct(name: str, truth, predicted, options: Options = Options()) -> bool | None:
    """True or False, or None when the field isn't scored (only with score_absent=False)."""
    if truth is None and not options.score_absent:
        return None
    if not options.normalise:
        return _raw(predicted) == _raw(truth)
    normalise = NORMALISERS[name]
    want, got = normalise(truth), normalise(predicted)
    if got is INVALID:
        return False
    return want == got


def _item_key(item: dict) -> tuple | None:
    try:
        key = (
            norm_text(item.get("description")),
            *(norm_money(item.get(k)) for k in ("quantity", "unit_price", "amount")),
        )
    except AttributeError:  # not a dict
        return None
    return None if any(part is INVALID for part in key) else key


@dataclass
class DocumentScore:
    document: str
    fields: dict[str, bool | None] = field(default_factory=dict)
    items_matched: int = 0
    items_true: int = 0
    items_predicted: int = 0
    failed: bool = False  # the response was unusable: every field counts as wrong

    @property
    def correct(self) -> int:
        return sum(1 for v in self.fields.values() if v)

    @property
    def scored(self) -> int:
        return sum(1 for v in self.fields.values() if v is not None)

    @property
    def exact(self) -> bool:
        return self.correct == self.scored and self.items_matched == self.items_true == self.items_predicted


def score_document(
    document: str, truth: Invoice, predicted: dict | None, options: Options = Options()
) -> DocumentScore:
    true_values = truth.model_dump(mode="json")
    score = DocumentScore(document, items_true=len(truth.line_items))
    if predicted is None:
        score.failed = True
        score.fields = {
            name: (None if true_values[name] is None and not options.score_absent else False) for name in HEADER_FIELDS
        }
        return score
    for name in HEADER_FIELDS:
        score.fields[name] = field_correct(name, true_values[name], predicted.get(name), options)
    # Line items match one to one, and an item counts only if all four of its values are right.
    predicted_items = predicted.get("line_items") or []
    true_keys = Counter(_item_key(i) for i in true_values["line_items"])
    predicted_keys = Counter(k for k in (_item_key(i) for i in predicted_items) if k is not None)
    score.items_predicted = len(predicted_items)
    score.items_matched = sum((true_keys & predicted_keys).values())
    return score


def accuracy(scores: list[DocumentScore]) -> float:
    scored = sum(s.scored for s in scores)
    return sum(s.correct for s in scores) / scored if scored else float("nan")


def item_f1(scores: list[DocumentScore]) -> tuple[float, float, float]:
    matched = sum(s.items_matched for s in scores)
    predicted = sum(s.items_predicted for s in scores)
    true = sum(s.items_true for s in scores)
    precision = matched / predicted if predicted else 0.0
    recall = matched / true if true else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def bootstrap(
    scores: list[DocumentScore], statistic=accuracy, samples: int = 2000, seed: int = 0
) -> tuple[float, float]:
    """A 95% percentile interval: resample documents with replacement and recompute the statistic."""
    rng = random.Random(seed)
    n = len(scores)
    values = sorted(statistic([scores[rng.randrange(n)] for _ in range(n)]) for _ in range(samples))
    return values[int(0.025 * samples)], values[int(0.975 * samples) - 1]


def paired_difference(
    a: list[DocumentScore], b: list[DocumentScore], statistic=accuracy, samples: int = 2000, seed: int = 0
) -> tuple[float, float, float]:
    """B minus A on the same documents, with a 95% interval from resampling documents in pairs."""
    by_doc = {s.document: s for s in a}
    pairs = [(by_doc[s.document], s) for s in b if s.document in by_doc]
    if len(pairs) != len(a) or len(pairs) != len(b):
        raise ValueError("a paired comparison needs scores for the same documents")
    rng = random.Random(seed)
    n = len(pairs)
    diffs = []
    for _ in range(samples):
        sample = [pairs[rng.randrange(n)] for _ in range(n)]
        diffs.append(statistic([y for _, y in sample]) - statistic([x for x, _ in sample]))
    diffs.sort()
    return statistic(b) - statistic(a), diffs[int(0.025 * samples)], diffs[int(0.975 * samples) - 1]


def per_field(scores: list[DocumentScore]) -> dict[str, float]:
    result = {}
    for name in HEADER_FIELDS:
        values = [s.fields[name] for s in scores if s.fields.get(name) is not None]
        result[name] = sum(values) / len(values) if values else float("nan")
    return result


def by_tag(scores: list[DocumentScore], tags: dict[str, dict]) -> dict[str, dict[str, float]]:
    """Field accuracy for each value of each tag: by layout, by locale, scanned or not, and so on."""
    groups: dict[str, dict[str, list[DocumentScore]]] = {}
    for s in scores:
        for key, value in tags[s.document].items():
            groups.setdefault(key, {}).setdefault(str(value), []).append(s)
    return {
        key: {value: accuracy(members) for value, members in sorted(values.items())}
        for key, values in sorted(groups.items())
    }
