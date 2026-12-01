from datetime import date
from decimal import Decimal

import pytest

from extraction_evals.schema import Invoice, LineItem
from extraction_evals.score import (
    INVALID,
    DocumentScore,
    Options,
    accuracy,
    bootstrap,
    field_correct,
    item_f1,
    norm_date,
    norm_money,
    paired_difference,
    score_document,
)


def invoice(**changes) -> Invoice:
    values = dict(
        invoice_number="INV-2026-00417",
        invoice_date=date(2026, 3, 4),
        due_date=None,
        vendor_name="Northwind Supplies Ltd",
        customer_name="Bluebird Labs Inc.",
        currency="EUR",
        subtotal=Decimal("1234.50"),
        tax=Decimal("246.90"),
        total=Decimal("1481.40"),
        line_items=[
            LineItem(
                description="Toner cartridge, black",
                quantity=Decimal(3),
                unit_price=Decimal("45.00"),
                amount=Decimal("135.00"),
            ),
            LineItem(
                description="Delivery and handling",
                quantity=Decimal(1),
                unit_price=Decimal("12.50"),
                amount=Decimal("12.50"),
            ),
        ],
    )
    values.update(changes)
    return Invoice(**values)


def prediction(truth: Invoice, **changes) -> dict:
    values = truth.model_dump(mode="json")
    values.update(changes)
    return values


@pytest.mark.parametrize(
    "value", ["1234.50", "1,234.50", "1.234,50", "1 234,50", "€1,234.50", "1.234,50 EUR", 1234.5, Decimal("1234.50")]
)
def test_amounts_in_every_format_mean_the_same(value):
    assert norm_money(value) == Decimal("1234.50")


def test_thousands_without_decimals_and_decimal_commas():
    assert norm_money("1,234") == Decimal("1234.00")
    assert norm_money("7,5") == Decimal("7.50")
    assert norm_money("abc") is INVALID and norm_money(True) is INVALID


@pytest.mark.parametrize("value", ["2026-03-04", "4 March 2026", "March 4, 2026", "4 Mar 2026", date(2026, 3, 4)])
def test_iso_and_spelled_out_dates_are_read(value):
    assert norm_date(value) == date(2026, 3, 4)


def test_an_ambiguous_date_cant_be_judged_right():
    # 04/03/2026 is 4 March to a French vendor and 3 April to an American reader.
    assert norm_date("04/03/2026") is INVALID
    assert field_correct("invoice_date", "2026-03-04", "04/03/2026") is False


def test_names_and_numbers_compare_after_normalising():
    assert field_correct("vendor_name", "Northwind Supplies Ltd", "northwind supplies ltd.")
    assert field_correct("invoice_number", "INV-2026-00417", "#inv-2026-00417")
    assert field_correct("currency", "EUR", "€")
    assert not field_correct("currency", "CAD", "$")  # a dollar sign doesn't say which dollar


def test_a_value_where_there_is_none_is_wrong_and_so_is_a_missing_one():
    assert field_correct("due_date", None, None)
    assert not field_correct("due_date", None, "2026-04-03")  # invented
    assert not field_correct("tax", "246.90", None)  # missed


def test_switched_off_normalisation_marks_correct_answers_wrong():
    raw = Options(normalise=False)
    assert field_correct("total", "1481.40", 1481.4)
    assert not field_correct("total", "1481.40", 1481.4, raw)
    assert not field_correct("invoice_date", "2026-03-04", "4 March 2026", raw)


def test_switched_off_absent_field_scoring_lets_invented_values_through():
    truth = invoice()  # no due date
    invented = prediction(truth, due_date="2026-04-03")
    assert score_document("d", truth, invented).fields["due_date"] is False
    assert score_document("d", truth, invented, Options(score_absent=False)).fields["due_date"] is None
    # So the inventing model scores as well as an honest one once absent fields are skipped.
    honest = score_document("d", truth, prediction(truth), Options(score_absent=False))
    assert accuracy([score_document("d", truth, invented, Options(score_absent=False))]) == accuracy([honest])


def test_a_perfect_prediction_is_exact():
    truth = invoice()
    score = score_document("d", truth, prediction(truth))
    assert score.correct == score.scored == 9 and score.exact


def test_line_items_match_one_to_one_in_any_order():
    truth = invoice()
    items = truth.model_dump(mode="json")["line_items"]
    swapped = score_document("d", truth, prediction(truth, line_items=list(reversed(items))))
    assert swapped.items_matched == 2
    one_wrong = [items[0], {**items[1], "amount": "13.50"}]
    assert score_document("d", truth, prediction(truth, line_items=one_wrong)).items_matched == 1
    doubled = score_document("d", truth, prediction(truth, line_items=[items[0], items[0]]))
    assert (doubled.items_matched, doubled.items_predicted) == (1, 2)


def test_an_unusable_response_counts_as_wrong_everywhere():
    score = score_document("d", invoice(), None)
    assert score.failed and score.correct == 0 and score.scored == 9


def test_item_f1():
    scores = [DocumentScore("a", items_matched=3, items_true=4, items_predicted=3)]
    precision, recall, f1 = item_f1(scores)
    assert (precision, recall) == (1.0, 0.75) and f1 == pytest.approx(6 / 7)


def documents(correct_per_doc: list[int], prefix="d") -> list[DocumentScore]:
    return [
        DocumentScore(f"{prefix}{i}", fields={f"f{j}": j < c for j in range(9)}) for i, c in enumerate(correct_per_doc)
    ]


def test_the_bootstrap_interval_contains_the_estimate_and_is_repeatable():
    scores = documents([9, 8, 7, 9, 6, 9, 8, 9, 5, 9] * 5)
    low, high = bootstrap(scores)
    assert low < accuracy(scores) < high
    assert bootstrap(scores) == (low, high)


def test_a_paired_difference_finds_a_real_gain_and_not_a_tiny_one():
    a = documents([6] * 40)
    clearly_better = documents([9] * 40)
    diff, low, high = paired_difference(a, clearly_better)
    assert diff > 0 and low > 0
    noisy = documents([7, 5] * 20)  # same total as a, shuffled per document
    diff, low, high = paired_difference(a, noisy)
    assert diff == 0 and low < 0 < high


def test_a_paired_difference_needs_the_same_documents():
    with pytest.raises(ValueError):
        paired_difference(documents([9, 9]), documents([9, 9], prefix="x"))


def test_swiss_and_indian_amounts_and_abbreviated_dates_are_read():
    assert norm_money("CHF 1'234.50") == Decimal("1234.50")
    assert norm_money("Rs. 1,23,456.50") == Decimal("123456.50")
    assert norm_date("04-Mar-2026") == date(2026, 3, 4)
