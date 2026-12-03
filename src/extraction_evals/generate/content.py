"""What goes on each invoice: the true field values, and every choice about how they're presented.

Everything comes from one seeded random.Random, so a seed always produces the same invoices. The
presentation choices (locale, labels, distractors, layout, scanned or not) are recorded as tags, so
scores can be broken down by what made a document hard.
"""

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from extraction_evals.schema import Invoice, LineItem

LAYOUTS = ("table", "two_column", "label_value", "letter")
# Only in the unseen set: layouts, labels and locales that neither the dev nor the test set contains.
UNSEEN_LAYOUTS = ("receipt", "boxed")
CENTS = Decimal("0.01")
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def money(value: Decimal) -> Decimal:
    return value.quantize(CENTS, rounding=ROUND_HALF_UP)


def _lakh(value: Decimal) -> str:
    """Indian grouping: the last three digits, then pairs, so 123456.5 is "1,23,456.50"."""
    whole, cents = f"{value:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(([head] if head else []) + groups + [tail]) + "." + cents


@dataclass(frozen=True)
class Locale:
    """How a vendor in one country writes dates, amounts and its tax line."""

    code: str
    currency: str
    symbol: str
    symbol_after: bool  # "1.234,50 €" rather than "$1,234.50"
    tax_name: str
    tax_rate: Decimal
    suffixes: tuple[str, ...]
    cities: tuple[str, ...]

    def date(self, d: date) -> str:
        month = MONTHS[d.month - 1]
        return {
            "us": f"{month} {d.day}, {d.year}",
            "uk": f"{d.day} {month} {d.year}",
            "de": f"{d.day:02d}.{d.month:02d}.{d.year}",
            "fr": f"{d.day:02d}/{d.month:02d}/{d.year}",  # day first: 04/03/2026 is 4 March
            "ca": d.isoformat(),
            "ch": f"{d.day}.{d.month}.{d.year}",
            "in": f"{d.day:02d}-{month[:3]}-{d.year}",
        }[self.code]

    def number(self, value: Decimal) -> str:
        text = f"{value:,.2f}"
        if self.code == "de":
            return text.replace(",", "_").replace(".", ",").replace("_", ".")
        if self.code == "fr":
            return text.replace(",", " ").replace(".", ",")
        if self.code == "ch":
            return text.replace(",", "'")
        if self.code == "in":
            return _lakh(value)
        return text

    def amount(self, value: Decimal, style: str) -> str:
        """An amount with its currency, as a symbol or as the ISO code."""
        number = self.number(value)
        if style == "code":
            return f"{number} {self.currency}" if self.symbol_after else f"{self.currency} {number}"
        return f"{number} {self.symbol}" if self.symbol_after else f"{self.symbol}{number}"


LOCALES = (
    Locale(
        "us",
        "USD",
        "$",
        False,
        "Sales tax",
        Decimal("0.0825"),
        ("Inc.", "LLC"),
        ("Denver", "Austin", "Portland", "Columbus"),
    ),
    Locale(
        "uk", "GBP", "£", False, "VAT", Decimal("0.20"), ("Ltd", "Limited"), ("Leeds", "Bristol", "Glasgow", "Norwich")
    ),
    Locale("de", "EUR", "€", True, "VAT", Decimal("0.19"), ("GmbH",), ("Leipzig", "Bremen", "Mainz", "Kassel")),
    Locale("fr", "EUR", "€", True, "VAT", Decimal("0.20"), ("SARL", "SAS"), ("Lyon", "Nantes", "Lille", "Rennes")),
    Locale(
        "ca", "CAD", "$", False, "HST", Decimal("0.13"), ("Inc.", "Ltd."), ("Ottawa", "Halifax", "Calgary", "Waterloo")
    ),
)

LABELS = {
    "invoice_number": ("Invoice No.", "Invoice #", "Inv #", "Invoice number", "Reference"),
    "invoice_date": ("Invoice date", "Date", "Issued", "Date of issue"),
    "due_date": ("Due date", "Payment due", "Due by", "Pay by"),
    "bill_to": ("Bill to", "Customer", "Billed to", "Invoice to"),
    "subtotal": ("Subtotal", "Net amount", "Total before tax"),
    "total": ("Total", "Amount due", "Total due", "Balance due"),
}

UNSEEN_LOCALES = (
    Locale("ch", "CHF", "CHF ", False, "VAT", Decimal("0.081"), ("AG", "SA"), ("Basel", "Bern", "Lausanne", "Lucerne")),
    Locale(
        "in", "INR", "Rs. ", False, "GST", Decimal("0.18"), ("Pvt. Ltd.", "LLP"), ("Pune", "Jaipur", "Kochi", "Indore")
    ),
)

UNSEEN_LABELS = {
    "invoice_number": ("Bill No.", "Document number", "Invoice ID"),
    "invoice_date": ("Billing date", "Dated", "Date issued"),
    "due_date": ("Payment deadline", "Settle by", "Payable before"),
    "bill_to": ("Sold to", "Client", "Recipient"),
    "subtotal": ("Net total", "Sum of items", "Goods value"),
    "total": ("Grand total", "Total payable", "Amount payable"),
}

FIRST = (
    "Northwind",
    "Bluebird",
    "Copperline",
    "Harbor",
    "Juniper",
    "Meridian",
    "Oakridge",
    "Pinecrest",
    "Redwood",
    "Silverline",
    "Summit",
    "Tidewater",
    "Willow",
    "Granite",
    "Lakeside",
    "Brightwater",
    "Foxglove",
    "Kestrel",
)
SECOND = (
    "Supplies",
    "Logistics",
    "Consulting",
    "Software",
    "Print Works",
    "Engineering",
    "Trading",
    "Analytics",
    "Studio",
    "Systems",
    "Outfitters",
    "Labs",
)
STREETS = (
    "Station Road",
    "Mill Lane",
    "Harbour Street",
    "Elm Avenue",
    "Market Square",
    "Canal Walk",
    "Park Row",
    "Bridge Street",
    "Orchard Way",
)

# Description, unit price range, and whether quantities can be fractional (hours).
PRODUCTS = (
    ("Consulting, senior engineer (hours)", (95, 160), True),
    ("Project management (hours)", (70, 120), True),
    ("Design review workshop", (400, 900), False),
    ("A4 copy paper, box of 5 reams", (22, 34), False),
    ("Toner cartridge, black", (45, 90), False),
    ("Software licence, annual seat", (120, 480), False),
    ("Website hosting, monthly", (15, 60), False),
    ("Cat6 network cable, 3 m", (4, 9), False),
    ("Office chair, ergonomic", (180, 420), False),
    ("27-inch monitor", (210, 380), False),
    ("USB-C docking station", (90, 220), False),
    ("Delivery and handling", (12, 45), False),
    ("Translation, per 1,000 words", (60, 140), False),
    ("Data migration (hours)", (80, 140), True),
    ("Laptop stand, aluminium", (25, 70), False),
    ("Whiteboard markers, pack of 12", (8, 16), False),
    ("Server rack rental, monthly", (150, 400), False),
    ("Training session, half day", (350, 750), False),
    ("Shipping cartons, bundle of 25", (18, 40), False),
    ("Wireless keyboard and mouse", (35, 85), False),
)


@dataclass
class Spec:
    """One invoice: its true values and how it's laid out and worded."""

    document: str
    invoice: Invoice
    locale: Locale
    layout: str
    scanned: bool
    multipage: bool
    currency_style: str
    labels: dict[str, str]
    vendor_address: list[str]
    customer_address: list[str]
    po_number: str | None = None
    order_date: date | None = None
    previous_invoice: tuple[str, Decimal, date] | None = None
    # The hard tier: things whose right answer depends on how a field is defined.
    discount: tuple[Decimal, Decimal] | None = None  # (rate, amount), taken off the subtotal before tax
    deposit: tuple[Decimal, date] | None = None  # already paid: the balance due is total minus this
    ship_to: tuple[str, list[str]] | None = None  # a different company receiving the goods
    scan_quality: str = "none"  # "clean", "fax" or "photo" when scanned
    tags: dict[str, str | bool] = field(default_factory=dict)


def _company(rng: random.Random, locale: Locale, avoid: str = "") -> str:
    while True:
        name = f"{rng.choice(FIRST)} {rng.choice(SECOND)} {rng.choice(locale.suffixes)}"
        if name.split()[0] not in avoid:
            return name


def _address(rng: random.Random, locale: Locale) -> list[str]:
    return [f"{rng.randint(2, 240)} {rng.choice(STREETS)}", rng.choice(locale.cities)]


def _invoice_number(rng: random.Random, year: int) -> str:
    n = rng.randint(100, 99999)
    return rng.choice((f"INV-{year}-{n:05d}", f"{rng.choice('ABKM')}{n:06d}", f"{year}/{n:04d}", f"{n:05d}"))


def _line_items(rng: random.Random, count: int) -> list[LineItem]:
    items = []
    # Products repeat only on invoices long enough to need them (the multi-page ones).
    pool = PRODUCTS * (1 + (count - 1) // len(PRODUCTS))
    for description, (low, high), hourly in rng.sample(pool, count):
        quantity = (
            Decimal(rng.choice(("1.5", "2.5", "4", "7.5", "12", "16"))) if hourly else Decimal(rng.randint(1, 12))
        )
        unit_price = money(Decimal(rng.randint(low * 100, high * 100)) / 100)
        items.append(
            LineItem(
                description=description, quantity=quantity, unit_price=unit_price, amount=money(quantity * unit_price)
            )
        )
    return items


def make_spec(rng: random.Random, index: int, document: str, unseen: bool = False) -> Spec:
    """One invoice. `unseen` draws from layouts, labels and locales the dev and test sets never use, and
    has no scans, so a drop in accuracy there comes from the variation alone."""
    # Layout and scanning are spread evenly: one invoice in four is scanned, and in every run of 16 each
    # layout is scanned once. Everything else is random.
    if unseen:
        layout, scanned = UNSEEN_LAYOUTS[index % len(UNSEEN_LAYOUTS)], False
        locale = rng.choice(LOCALES + UNSEEN_LOCALES)
    else:
        layout, scanned = LAYOUTS[index % len(LAYOUTS)], index % 16 in (0, 5, 10, 15)
        locale = rng.choice(LOCALES)
    multipage = rng.random() < 0.15

    issued = date(2026, 1, 1) + timedelta(days=rng.randint(0, 300))
    due = None if rng.random() < 0.2 else issued + timedelta(days=rng.choice((14, 30, 45, 60)))
    items = _line_items(rng, rng.randint(40, 50) if multipage else rng.randint(1, 6))
    # Definitions, as the README and prompt v2 state them: the subtotal is the sum of the line items before
    # any discount; tax is charged on the discounted amount; the total includes tax, after the discount and
    # before any deposit already paid is taken off.
    subtotal = money(sum((i.amount for i in items), Decimal(0)))
    discount = None
    if rng.random() < 0.3:
        rate = Decimal(rng.choice(("0.05", "0.10", "0.15")))
        discount = (rate, money(subtotal * rate))
    net = subtotal - (discount[1] if discount else Decimal(0))
    tax_exempt = rng.random() < 0.12
    tax = None if tax_exempt else money(net * locale.tax_rate)
    total = net + (tax or Decimal(0))
    deposit = None
    if rng.random() < 0.25:
        paid = money(total * Decimal(rng.choice(("0.2", "0.25", "0.3", "0.5"))))
        deposit = (paid, issued - timedelta(days=rng.randint(5, 40)))
    vendor = _company(rng, locale)

    invoice = Invoice(
        invoice_number=_invoice_number(rng, issued.year),
        invoice_date=issued,
        due_date=due,
        vendor_name=vendor,
        customer_name=_company(rng, locale, avoid=vendor),
        currency=locale.currency,
        subtotal=subtotal,
        tax=tax,
        total=total,
        line_items=items,
    )
    spec = Spec(
        document=document,
        invoice=invoice,
        locale=locale,
        layout=layout,
        scanned=scanned,
        multipage=multipage,
        currency_style=rng.choice(("symbol", "code")),
        labels={name: rng.choice(options) for name, options in (UNSEEN_LABELS if unseen else LABELS).items()},
        vendor_address=_address(rng, locale),
        customer_address=_address(rng, locale),
        discount=discount,
        deposit=deposit,
    )
    if deposit:
        # With a deposit, "Balance due" is what's left to pay, so the total can't carry that label.
        spec.labels["total"] = rng.choice(("Invoice total", "Total"))
    if rng.random() < 0.3:
        spec.ship_to = (_company(rng, locale, avoid=vendor + invoice.customer_name), _address(rng, locale))
    if scanned:
        # Half the scans are worse than a flatbed's: a fax, or a phone photo.
        spec.scan_quality = ("clean", "fax", "photo")[(index // 5) % 3]
    # Distractors: numbers and dates that look like the answer but aren't.
    if rng.random() < 0.4:
        spec.po_number = f"PO-{rng.randint(10000, 99999)}"
    if rng.random() < 0.3:
        spec.order_date = issued - timedelta(days=rng.randint(3, 20))
    if rng.random() < 0.25:
        previous = money(Decimal(rng.randint(20000, 400000)) / 100)
        spec.previous_invoice = (
            _invoice_number(rng, issued.year),
            previous,
            issued - timedelta(days=rng.randint(25, 60)),
        )

    spec.tags = {
        "layout": layout,
        "locale": locale.code,
        "scanned": scanned,
        "multipage": multipage,
        "currency_style": spec.currency_style,
        "no_due_date": due is None,
        "tax_exempt": tax_exempt,
        "po_number": spec.po_number is not None,
        "order_date": spec.order_date is not None,
        "previous_invoice": spec.previous_invoice is not None,
        # 04/03/2026 reads as 3 April to anyone assuming month first.
        "ambiguous_date": locale.code in ("de", "fr", "ch") and issued.day <= 12 and issued.day != issued.month,
        "invoice_number_label": spec.labels["invoice_number"],
        "total_label": spec.labels["total"],
        "discount": discount is not None,
        "deposit": deposit is not None,
        "ship_to": spec.ship_to is not None,
        "scan_quality": spec.scan_quality,
    }
    if unseen:
        spec.tags["new_locale"] = locale in UNSEEN_LOCALES
    return spec
