import io
from collections import Counter
from datetime import date
from decimal import Decimal

import pytest
from pypdf import PdfReader

from extraction_evals.generate import generate_set, load_set
from extraction_evals.generate.content import LOCALES, money
from extraction_evals.pdftext import text_layer


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    directory = tmp_path_factory.mktemp("sample")
    return directory, generate_set(directory, seed=7, count=40)


def test_the_same_seed_writes_byte_identical_files(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate_set(a, seed=3, count=8)
    generate_set(b, seed=3, count=8)
    files = sorted(p.name for p in a.iterdir())
    assert len(files) == 16
    for name in files:
        assert (a / name).read_bytes() == (b / name).read_bytes(), name


def test_every_answer_adds_up():
    import random

    from extraction_evals.generate.content import make_spec

    rng = random.Random(9)
    for index in range(200):
        spec = make_spec(rng, index, f"{index:04d}")
        inv = spec.invoice
        for item in inv.line_items:
            assert item.amount == money(item.quantity * item.unit_price)
        assert inv.subtotal == sum((i.amount for i in inv.line_items), Decimal(0))
        # The total is after any discount and includes tax; a deposit doesn't change it.
        discount = spec.discount[1] if spec.discount else Decimal(0)
        assert inv.total == inv.subtotal - discount + (inv.tax or Decimal(0))
        if inv.tax is not None:
            assert inv.tax == money((inv.subtotal - discount) * spec.locale.tax_rate)
        if spec.deposit:
            assert Decimal(0) < spec.deposit[0] < inv.total
            assert spec.labels["total"] in ("Invoice total", "Total")  # "Balance due" is the balance's
        assert inv.due_date is None or inv.due_date > inv.invoice_date


def test_layouts_and_scans_are_spread_evenly(sample):
    _, truths = sample
    assert set(Counter(t.tags["layout"] for t in truths).values()) == {10}
    assert sum(t.tags["scanned"] for t in truths) == 10
    qualities = Counter(t.tags["scan_quality"] for t in truths if t.tags["scanned"])
    assert set(qualities) == {"clean", "fax", "photo"} and qualities["clean"] >= 4


def test_a_scan_has_no_text_layer_and_the_rest_show_their_invoice_number(sample):
    directory, truths = sample
    for t in truths:
        text = text_layer((directory / f"{t.document}.pdf").read_bytes())
        if t.tags["scanned"]:
            assert text == ""
        else:
            assert t.invoice.invoice_number in text


def test_long_invoices_run_onto_more_pages(sample):
    directory, truths = sample
    long = [t for t in truths if t.tags["multipage"]]
    assert long, "the sample should include a multi-page invoice"
    for t in long:
        assert len(PdfReader(io.BytesIO((directory / f"{t.document}.pdf").read_bytes())).pages) >= 2


def test_regenerating_removes_documents_from_a_larger_earlier_set(tmp_path):
    generate_set(tmp_path, seed=1, count=6)
    generate_set(tmp_path, seed=1, count=3)
    assert len(load_set(tmp_path)) == 3 and len(list(tmp_path.glob("*.pdf"))) == 3


def test_locales_write_dates_and_amounts_their_own_way():
    by_code = {loc.code: loc for loc in LOCALES}
    day, amount = date(2026, 3, 4), Decimal("1234.50")
    assert [by_code[c].date(day) for c in ("us", "uk", "de", "fr", "ca")] == [
        "March 4, 2026",
        "4 March 2026",
        "04.03.2026",
        "04/03/2026",
        "2026-03-04",
    ]
    assert by_code["de"].amount(amount, "symbol") == "1.234,50 €"
    assert by_code["fr"].amount(amount, "code") == "1 234,50 EUR"
    assert by_code["us"].amount(amount, "symbol") == "$1,234.50"
    assert by_code["ca"].amount(amount, "code") == "CAD 1,234.50"


def test_the_unseen_set_uses_only_layouts_labels_and_locales_the_others_never_do(tmp_path):
    from extraction_evals.generate.content import LABELS, UNSEEN_LABELS, UNSEEN_LAYOUTS, UNSEEN_LOCALES

    truths = generate_set(tmp_path, seed=5, count=16, unseen=True)
    assert {t.tags["layout"] for t in truths} == set(UNSEEN_LAYOUTS)
    assert not any(t.tags["scanned"] for t in truths)
    assert all(t.tags["invoice_number_label"] in UNSEEN_LABELS["invoice_number"] for t in truths)
    assert not set(UNSEEN_LABELS["invoice_number"]) & set(LABELS["invoice_number"])
    assert {t.tags["locale"] for t in truths if t.tags["new_locale"]} <= {loc.code for loc in UNSEEN_LOCALES}
    for t in truths:
        assert t.invoice.invoice_number in text_layer((tmp_path / f"{t.document}.pdf").read_bytes())


def test_swiss_and_indian_formats():
    from extraction_evals.generate.content import UNSEEN_LOCALES

    ch, india = UNSEEN_LOCALES
    assert ch.amount(Decimal("1234.50"), "code") == "CHF 1'234.50"
    assert india.amount(Decimal("123456.50"), "symbol") == "Rs. 1,23,456.50"
    assert india.number(Decimal("12345678.00")) == "1,23,45,678.00"
    assert india.number(Decimal("999.00")) == "999.00"
    assert (ch.date(date(2026, 3, 4)), india.date(date(2026, 3, 4))) == ("4.3.2026", "04-Mar-2026")
