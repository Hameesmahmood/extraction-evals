"""The non-LLM baseline: read the PDF's text layer, then find each field with labels and patterns.

It's a fair attempt at what a developer would write in an afternoon: label synonyms, values on the
same line or just below the label, locale-aware numbers, and a line-item parser for each layout's
row shape. Rules were written against the development set only. A scan has no text layer, so the
baseline returns nothing for it; it doesn't run OCR.
"""

import re
from datetime import datetime

from extraction_evals.pdftext import text_layer
from extraction_evals.score import INVALID, norm_money

MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
DATE = (
    rf"(\d{{4}}-\d{{2}}-\d{{2}}|\d{{2}}\.\d{{2}}\.\d{{4}}|\d{{2}}/\d{{2}}/\d{{4}}|\d{{1,2}} {MONTH} \d{{4}}"
    rf"|{MONTH} \d{{1,2}}, \d{{4}})"
)
NUMBER = r"\d{1,3}(?:[., ]\d{3})*[.,]\d{2}"
AMOUNT = rf"(?:(?:USD|GBP|EUR|CAD) ?)?[$£€]?({NUMBER})"  # one group: the number
CODES = ("USD", "GBP", "EUR", "CAD")

LABELS = {
    "invoice_number": r"(?:Invoice No\.|Invoice #|Inv #|Invoice number|Reference)",
    "invoice_date": r"(?:Invoice date|Date of issue|Issued|(?<!Due )(?<!Order )(?<!due )\bDate)",
    "due_date": r"(?:Due date|Payment due|Due by|Pay by|payable by)",
    # "come to" first: in a letter with a discount, the net amount comes after it and isn't the subtotal.
    "subtotal": r"(?:Subtotal|Net amount|Total before tax|come to|net amount is)",
    # "Invoice total" first: with a deposit, "Balance due" is what's left to pay, not the total.
    "total": r"(?:Invoice total|invoice total is|Total due|Amount due|Balance due|total due is|Total(?! before))",
    "bill_to": r"(?:Bill to|Billed to|Invoice to|Customer)",
}

ITEM_ROWS = (
    # Table and two-column layouts: description, then quantity, unit price and amount in columns.
    re.compile(rf"^\s*(.+?)\s{{2,}}(\d+(?:\.\d+)?)\s{{2,}}({NUMBER})\s{{2,}}({NUMBER})\s*$"),
    # Label-value lists: "3. Toner cartridge - 2 x 45.00 = 90.00".
    re.compile(rf"^\s*\d+\.\s+(.+?) - (\d+(?:\.\d+)?) x ({NUMBER}) = ({NUMBER})\s*$"),
    # Letters: "- Toner cartridge: 2 at 45.00, 90.00".
    re.compile(rf"^\s*- (.+?): (\d+(?:\.\d+)?) at ({NUMBER}), ({NUMBER})\s*$"),
)


def parse_date(text: str) -> str | None:
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%d %B %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse_amount(text: str) -> str | None:
    value = norm_money(text)
    return None if value is None or value is INVALID else str(value)


def _after_label(lines: list[str], flat: str, label: str, value: str) -> str | None:
    """The first match of `value` after `label`: on the same line, just below it (two-column), or in prose."""
    for i, line in enumerate(lines):
        for m in re.finditer(label, line):
            same_line = re.match(rf"\s*:?\s*{value}", line[m.end() :])
            if same_line:
                return same_line.group(1)
            if line[m.end() :].strip(" :"):
                continue
            # The label ends the line: look for the value starting in the same column below it.
            for below in lines[i + 1 : i + 3]:
                found = re.match(rf"\s*{value}", below[m.start() :])
                if found:
                    return found.group(1)
    m = re.search(rf"{label}\s*:?\s*{value}", flat)
    return m.group(1) if m else None


def _first_segment(line: str) -> str:
    return re.split(r"\s{2,}", line.strip())[0]


def _currency(text: str) -> str | None:
    for code in CODES:
        if re.search(rf"\b{code}\b", text):
            return code
    if "£" in text:
        return "GBP"
    if "€" in text:
        return "EUR"
    if "$" in text:
        return "CAD" if "HST" in text else "USD"
    return None


def _tax(lines: list[str], flat: str) -> str | None:
    # A tax line always shows its rate: "VAT (20%)  1,151.41" or "Sales tax at 8.25% ($103.84)".
    for source in [*lines, flat]:
        m = re.search(rf"\b(?:VAT|Sales tax|HST)\b[^%\n]{{0,12}}%\)?:?\s*\(?\s*{AMOUNT}", source)
        if m:
            return parse_amount(m.group(1))
    return None


def _vendor(lines: list[str]) -> str | None:
    for i, line in enumerate(lines):
        if m := re.match(r"\s*Vendor:\s*(.+)$", line):
            return m.group(1).strip()
        if line.strip().startswith("From") and _first_segment(line) == "From" and i + 1 < len(lines):
            return _first_segment(lines[i + 1])
    for line in lines:
        segment = _first_segment(line)
        if segment and segment.lower() != "invoice":
            return segment
    return None


def _customer(lines: list[str], flat: str) -> str | None:
    if m := re.search(r"Dear accounts team at (.+?),", flat):
        return m.group(1)
    for i, line in enumerate(lines):
        m = re.match(rf"\s*{LABELS['bill_to']}(.*)$", line)
        if not m:
            continue
        # A value on the label's own line must follow it closely; past a wide gap is the next column.
        if re.match(r":?\s{0,2}\S", m.group(1)):
            return _first_segment(m.group(1).lstrip(" :"))
        for below in lines[i + 1 : i + 3]:
            if below.strip():
                return _first_segment(below)
    return None


def _line_items(lines: list[str]) -> list[dict]:
    items = []
    for line in lines:
        for pattern in ITEM_ROWS:
            if m := pattern.match(line):
                description, quantity, unit_price, amount = m.groups()
                items.append(
                    {
                        "description": description.strip(),
                        "quantity": quantity,
                        "unit_price": parse_amount(unit_price),
                        "amount": parse_amount(amount),
                    }
                )
                break
    return items


def extract_text(text: str) -> dict:
    lines = text.splitlines()
    flat = " ".join(text.split())
    number = _after_label(lines, flat, LABELS["invoice_number"], r"([A-Z0-9][\w/\-]*\d[\w/\-]*)")
    issued = _after_label(lines, flat, LABELS["invoice_date"], DATE)
    if issued is None:  # letters date the whole letter instead of labelling it
        m = re.search(DATE, flat)
        issued = m.group(1) if m else None
    due = _after_label(lines, flat, LABELS["due_date"], DATE)
    subtotal = _after_label(lines, flat, LABELS["subtotal"], AMOUNT)
    total = _after_label(lines, flat, LABELS["total"], AMOUNT)
    return {
        "invoice_number": number,
        "invoice_date": parse_date(issued) if issued else None,
        "due_date": parse_date(due) if due else None,
        "vendor_name": _vendor(lines) if text else None,
        "customer_name": _customer(lines, flat),
        "currency": _currency(text),
        "subtotal": parse_amount(subtotal) if subtotal else None,
        "tax": _tax(lines, flat),
        "total": parse_amount(total) if total else None,
        "line_items": _line_items(lines),
    }


def extract(pdf: bytes) -> dict:
    return extract_text(text_layer(pdf))
