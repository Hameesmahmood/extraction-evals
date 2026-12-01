"""Draws an invoice Spec as a PDF in one of four layouts, and turns a PDF into a scanned-looking one.

PDFs are written with ReportLab's invariant mode (no timestamps or random IDs), so the same Spec
always gives the same bytes. Scans are made by rendering each page to an image, rotating it slightly,
adding noise and blur, and saving it as a JPEG inside a new PDF: no text layer, as with a real scan.
"""

import io
import random

import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen.canvas import Canvas

from extraction_evals.generate.content import Spec

WIDTH, HEIGHT = A4
LEFT, RIGHT, TOP, BOTTOM = 50, WIDTH - 50, HEIGHT - 50, 60
GREY = 0.35


class Page:
    """A canvas with a cursor that moves down the page and starts a new page when it runs out."""

    def __init__(self, canvas: Canvas, spec: Spec):
        self.c, self.spec, self.y = canvas, spec, TOP

    def text(self, x: float, s: str, size: float = 10, bold: bool = False, align: str = "left", grey=False):
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.c.setFillGray(GREY if grey else 0)
        draw = {
            "left": self.c.drawString,
            "right": self.c.drawRightString,
            "center": self.c.drawCentredString,
        }
        draw[align](x, self.y, s)

    def down(self, step: float):
        self.y -= step

    def room(self, needed: float):
        """Starts a new page, with a continuation header, if `needed` points won't fit."""
        if self.y - needed >= BOTTOM:
            return
        self.c.showPage()
        self.y = TOP
        self.text(LEFT, f"{self.spec.invoice.vendor_name}, continued", 9, grey=True)
        self.down(24)

    def para(self, s: str, size: float = 10, width: float = RIGHT - LEFT, x: float = LEFT):
        for line in simpleSplit(s, "Helvetica", size, width):
            self.room(size + 4)
            self.text(x, line, size)
            self.down(size + 4)

    def rule(self):
        self.c.setStrokeGray(0.6)
        self.c.line(LEFT, self.y + 4, RIGHT, self.y + 4)


def _meta(spec: Spec) -> list[tuple[str, str]]:
    """The label-value pairs near the top: the invoice's own and the distractors, in a fixed order."""
    inv, loc, lab = spec.invoice, spec.locale, spec.labels
    rows = [(lab["invoice_number"], inv.invoice_number), (lab["invoice_date"], loc.date(inv.invoice_date))]
    if spec.order_date:
        rows.append(("Order date", loc.date(spec.order_date)))
    if spec.po_number:
        rows.append(("PO number", spec.po_number))
    if inv.due_date:
        rows.append((lab["due_date"], loc.date(inv.due_date)))
    return rows


def _totals(spec: Spec) -> list[tuple[str, str, bool]]:
    inv, loc, style = spec.invoice, spec.locale, spec.currency_style
    rows = [(spec.labels["subtotal"], loc.amount(inv.subtotal, style), False)]
    if inv.tax is not None:
        rate = f"{float(loc.tax_rate * 100):g}%"
        rows.append((f"{loc.tax_name} ({rate})", loc.amount(inv.tax, style), False))
    rows.append((spec.labels["total"], loc.amount(inv.total, style), True))
    return rows


def _previous_note(spec: Spec) -> str | None:
    """A distractor: another invoice's number, amount and date."""
    if not spec.previous_invoice:
        return None
    number, amount, paid = spec.previous_invoice
    return (
        f"Previous invoice {number} for {spec.locale.amount(amount, spec.currency_style)} "
        f"was paid on {spec.locale.date(paid)}. Thank you."
    )


def _notes(spec: Spec) -> list[str]:
    notes = []
    if spec.invoice.tax is None:
        notes.append(f"No {spec.locale.tax_name} charged: the supply is exempt.")
    if previous := _previous_note(spec):
        notes.append(previous)
    if spec.invoice.due_date is None:
        notes.append("Payment terms: on receipt.")
    return notes


def _items_table(p: Page, spec: Spec, cols: tuple[float, float, float], grid: bool):
    """Description, quantity, unit price and amount, right-aligned at the three column positions."""
    num = spec.locale.number
    p.room(40)
    p.text(LEFT, "Description", 9, bold=True)
    for x, head in zip(cols, ("Qty", "Unit price", "Amount"), strict=True):
        p.text(x, head, 9, bold=True, align="right")
    p.down(6)
    if grid:
        p.rule()
    p.down(12)
    for item in spec.invoice.line_items:
        p.room(16)
        p.text(LEFT, item.description, 9.5)
        for x, value in zip(cols, (f"{item.quantity:g}", num(item.unit_price), num(item.amount)), strict=True):
            p.text(x, value, 9.5, align="right")
        p.down(15)
    if grid:
        p.rule()
    p.down(10)


def _totals_block(p: Page, spec: Spec, label_x: float, value_x: float = RIGHT):
    for label, value, bold in _totals(spec):
        p.room(18)
        p.text(label_x, label, 10, bold=bold)
        p.text(value_x, value, 10, bold=bold, align="right")
        p.down(16)


def _table(p: Page, spec: Spec):
    inv = spec.invoice
    p.text(LEFT, inv.vendor_name, 15, bold=True)
    p.text(RIGHT, "INVOICE", 20, bold=True, align="right")
    p.down(18)
    top = p.y
    for line in spec.vendor_address:
        p.text(LEFT, line, 9.5, grey=True)
        p.down(13)
    p.y = top - 8
    for label, value in _meta(spec):
        p.text(RIGHT - 110, f"{label}:", 9.5, align="right")
        p.text(RIGHT, value, 9.5, align="right")
        p.down(14)
    p.down(14)
    p.text(LEFT, spec.labels["bill_to"], 9, bold=True)
    p.down(14)
    for line in [inv.customer_name, *spec.customer_address]:
        p.text(LEFT, line, 10)
        p.down(13)
    p.down(18)
    _items_table(p, spec, (370, 450, RIGHT), grid=True)
    _totals_block(p, spec, 360)
    p.down(16)
    for note in _notes(spec):
        p.para(note, 9)


def _two_column(p: Page, spec: Spec):
    inv = spec.invoice
    p.text(LEFT, "Invoice", 22, bold=True)
    p.down(34)
    top, right = p.y, 330
    p.text(LEFT, "From", 8, grey=True)
    p.down(13)
    for line in [inv.vendor_name, *spec.vendor_address]:
        p.text(LEFT, line, 10)
        p.down(13)
    p.down(10)
    p.text(LEFT, spec.labels["bill_to"], 8, grey=True)
    p.down(13)
    for line in [inv.customer_name, *spec.customer_address]:
        p.text(LEFT, line, 10)
        p.down(13)
    bottom, p.y = p.y, top
    for label, value in _meta(spec):
        p.text(right, label, 8, grey=True)
        p.down(11)
        p.text(right, value, 10.5, bold=label == spec.labels["invoice_number"])
        p.down(17)
    p.y = min(p.y, bottom) - 24
    _items_table(p, spec, (380, 460, RIGHT), grid=False)
    _totals_block(p, spec, right)
    p.down(16)
    for note in _notes(spec):
        p.para(note, 9)


def _label_value(p: Page, spec: Spec):
    inv, num = spec.invoice, spec.locale.number
    rows = [
        ("Vendor", inv.vendor_name),
        ("Vendor address", ", ".join(spec.vendor_address)),
        (spec.labels["bill_to"], inv.customer_name),
        ("Customer address", ", ".join(spec.customer_address)),
        *_meta(spec),
    ]
    for label, value in rows:
        p.text(LEFT, f"{label}: {value}", 10.5)
        p.down(16)
    p.down(10)
    p.text(LEFT, "Items:", 10.5, bold=True)
    p.down(16)
    for i, item in enumerate(inv.line_items, 1):
        p.room(16)
        p.text(
            LEFT + 10,
            f"{i}. {item.description} - {item.quantity:g} x {num(item.unit_price)} = {num(item.amount)}",
            10,
        )
        p.down(15)
    p.down(10)
    for label, value, bold in _totals(spec):
        p.room(16)
        p.text(LEFT, f"{label}: {value}", 10.5, bold=bold)
        p.down(16)
    p.down(10)
    for note in _notes(spec):
        p.para(note, 9.5)


def _letter(p: Page, spec: Spec):
    inv, loc, style, num = spec.invoice, spec.locale, spec.currency_style, spec.locale.number
    p.text(WIDTH / 2, inv.vendor_name, 16, bold=True, align="center")
    p.down(15)
    p.text(WIDTH / 2, ", ".join(spec.vendor_address), 9, align="center", grey=True)
    p.down(36)
    p.text(RIGHT, f"{spec.vendor_address[-1]}, {loc.date(inv.invoice_date)}", 10, align="right")
    p.down(28)
    for line in [inv.customer_name, *spec.customer_address]:
        p.text(LEFT, line, 10)
        p.down(13)
    p.down(18)
    p.para(f"Dear accounts team at {inv.customer_name},")
    p.down(6)
    extras = []
    if spec.po_number:
        extras.append(f"against your order {spec.po_number}")
    if spec.order_date:
        extras.append(f"placed on {loc.date(spec.order_date)}")
    p.para(
        f"Please find below our invoice ({spec.labels['invoice_number']} {inv.invoice_number}) for the goods and "
        f"services supplied{' ' + ' '.join(extras) if extras else ''}."
    )
    p.down(6)
    for item in inv.line_items:
        p.para(
            f"- {item.description}: {item.quantity:g} at {num(item.unit_price)}, {num(item.amount)}",
            x=LEFT + 12,
        )
    p.down(6)
    sentence = f"The net amount is {loc.amount(inv.subtotal, style)}. "
    if inv.tax is not None:
        sentence += (
            f"With {loc.tax_name} at {float(loc.tax_rate * 100):g}% ({loc.amount(inv.tax, style)}), the total due is "
            f"{loc.amount(inv.total, style)}"
        )
    else:
        sentence += f"No {loc.tax_name} applies, so the total due is {loc.amount(inv.total, style)}"
    sentence += f", payable by {loc.date(inv.due_date)}." if inv.due_date else ", payable on receipt."
    p.para(sentence)
    if previous := _previous_note(spec):
        p.down(6)
        p.para(previous)
    p.down(14)
    p.para("Yours sincerely,")
    p.para(inv.vendor_name)


def _receipt(p: Page, spec: Spec):
    """Unseen set only: a narrow centred column, each item over two lines."""
    inv, num = spec.invoice, spec.locale.number
    left, right, middle = 160, WIDTH - 160, WIDTH / 2

    def dashes():
        p.text(middle, "-" * 52, 9, align="center", grey=True)
        p.down(14)

    p.text(middle, inv.vendor_name, 13, bold=True, align="center")
    p.down(14)
    p.text(middle, ", ".join(spec.vendor_address), 9, align="center", grey=True)
    p.down(24)
    p.text(middle, "TAX INVOICE", 11, bold=True, align="center")
    p.down(20)
    for label, value in _meta(spec):
        p.text(left, label, 9.5)
        p.text(right, value, 9.5, align="right")
        p.down(14)
    p.text(left, f"{spec.labels['bill_to']}: {inv.customer_name}", 9.5)
    p.down(13)
    p.text(left, ", ".join(spec.customer_address), 9, grey=True)
    p.down(16)
    dashes()
    for item in inv.line_items:
        p.room(30)
        p.text(left, item.description, 9.5)
        p.down(12)
        p.text(left + 12, f"{item.quantity:g} @ {num(item.unit_price)}", 9.5, grey=True)
        p.text(right, num(item.amount), 9.5, align="right")
        p.down(16)
    dashes()
    for label, value, bold in _totals(spec):
        p.room(16)
        p.text(left, label, 10, bold=bold)
        p.text(right, value, 10, bold=bold, align="right")
        p.down(15)
    p.down(10)
    for note in _notes(spec):
        p.para(note, 8.5, width=right - left, x=left)


def _boxed(p: Page, spec: Spec):
    """Unseen set only: details in a grid of labelled boxes, and item columns in a different order."""
    inv, num = spec.invoice, spec.locale.number
    p.text(LEFT, "INVOICE", 24, bold=True)
    top = p.y
    for line in [inv.vendor_name, *spec.vendor_address]:
        p.text(RIGHT, line, 9.5, align="right")
        p.down(13)
    p.y = min(p.y, top - 24) - 20
    gap, height = 10, 38
    width = (RIGHT - LEFT - 2 * gap) / 3

    def box(x: float, w: float, label: str, value: str):
        row = p.y
        p.c.setStrokeGray(0.6)
        p.c.rect(x, row - height + 12, w, height)
        p.text(x + 7, label, 7.5, grey=True)
        p.y = row - 15
        p.text(x + 7, value, 10.5)
        p.y = row

    meta = _meta(spec)
    for start in range(0, len(meta), 3):
        for col, (label, value) in enumerate(meta[start : start + 3]):
            box(LEFT + col * (width + gap), width, label, value)
        p.down(height + gap)
    client = f"{inv.customer_name}, {', '.join(spec.customer_address)}"
    box(LEFT, RIGHT - LEFT, spec.labels["bill_to"], client)
    p.down(height + 22)

    cols = {"#": LEFT, "Qty": LEFT + 62, "Description": LEFT + 78, "Unit price": 460, "Amount": RIGHT}
    p.text(cols["#"], "#", 9, bold=True)
    p.text(cols["Qty"], "Qty", 9, bold=True, align="right")
    p.text(cols["Description"], "Description", 9, bold=True)
    p.text(cols["Unit price"], "Unit price", 9, bold=True, align="right")
    p.text(cols["Amount"], "Amount", 9, bold=True, align="right")
    p.down(6)
    p.rule()
    p.down(12)
    for i, item in enumerate(inv.line_items, 1):
        p.room(16)
        p.text(cols["#"], str(i), 9.5, grey=True)
        p.text(cols["Qty"], f"{item.quantity:g}", 9.5, align="right")
        p.text(cols["Description"], item.description, 9.5)
        p.text(cols["Unit price"], num(item.unit_price), 9.5, align="right")
        p.text(cols["Amount"], num(item.amount), 9.5, align="right")
        p.down(15)
    p.rule()
    p.down(12)
    _totals_block(p, spec, 360)
    p.down(14)
    for note in _notes(spec):
        p.para(note, 9)


LAYOUT_FUNCTIONS = {
    "table": _table,
    "two_column": _two_column,
    "label_value": _label_value,
    "letter": _letter,
    "receipt": _receipt,
    "boxed": _boxed,
}


def render(spec: Spec) -> bytes:
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4, invariant=1)
    canvas.setTitle(f"Invoice {spec.document}")
    LAYOUT_FUNCTIONS[spec.layout](Page(canvas, spec), spec)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def scan(pdf: bytes, rng: random.Random) -> bytes:
    """Re-renders every page as a slightly rotated, noisy, blurred JPEG, leaving no text layer."""
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4, invariant=1)
    document = pdfium.PdfDocument(pdf)
    try:
        for page in document:
            image = page.render(scale=150 / 72).to_pil().convert("L")
            image = image.rotate(rng.uniform(-1.6, 1.6), resample=Image.Resampling.BICUBIC, fillcolor=255)
            # Noise from the seeded generator (PIL's own noise isn't seedable), at half size, then smoothed.
            w, h = image.width // 2, image.height // 2
            noise = Image.frombytes("L", (w, h), rng.randbytes(w * h)).resize(image.size, Image.Resampling.BILINEAR)
            image = Image.blend(image, noise, 0.1).filter(ImageFilter.GaussianBlur(0.6))
            jpeg = io.BytesIO()
            image.save(jpeg, "JPEG", quality=55)
            canvas.drawImage(ImageReader(jpeg), 0, 0, WIDTH, HEIGHT)
            canvas.showPage()
    finally:
        document.close()
    canvas.save()
    return buffer.getvalue()
