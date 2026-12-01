from extraction_evals.baseline import extract, extract_text
from extraction_evals.generate import generate_set
from extraction_evals.score import score_document

TWO_COLUMN = """\
Invoice

From                                                       Invoice number
Foxglove Analytics Inc.                                    B058993
209 Bridge Street                                          Invoice date
Waterloo                                                   2026-05-23
Bill to                                                    Due date
Pinecrest Supplies Ltd.                                    2026-06-06
"""


def test_a_value_below_its_label_in_the_same_column():
    got = extract_text(TWO_COLUMN)
    assert got["invoice_number"] == "B058993"
    assert (got["invoice_date"], got["due_date"]) == ("2026-05-23", "2026-06-06")
    assert got["vendor_name"] == "Foxglove Analytics Inc."


def test_the_next_column_on_the_labels_line_isnt_the_value():
    # "Bill to" shares its line with "Due date"; the customer is on the line below.
    assert extract_text(TWO_COLUMN)["customer_name"] == "Pinecrest Supplies Ltd."


def test_a_tax_line_with_a_colon_after_the_rate():
    assert extract_text("HST (13%): $1,233.54\nTotal: $10,722.30")["tax"] == "1233.54"


def test_a_letter_whose_due_date_wraps_onto_the_next_line():
    letter = "the total due is $1,362.49, payable by August\n18, 2026."
    got = extract_text(letter)
    assert (got["total"], got["due_date"]) == ("1362.49", "2026-08-18")


def test_european_amounts_and_day_first_dates():
    got = extract_text(
        "Issued:   27.10.2026\nSubtotal      7.080,82 €\nVAT (19%)    1.345,36 €\nAmount due   8.426,18 €"
    )
    assert got["invoice_date"] == "2026-10-27"
    assert (got["subtotal"], got["tax"], got["total"], got["currency"]) == (
        "7080.82",
        "1345.36",
        "8426.18",
        "EUR",
    )


def test_a_purchase_order_number_isnt_taken_for_the_invoice_number():
    got = extract_text("PO number:   PO-48213\nInvoice No.:   INV-2026-00417")
    assert got["invoice_number"] == "INV-2026-00417"


def test_generated_text_invoices_score_perfectly_and_scans_get_nothing(tmp_path):
    truths = generate_set(tmp_path, seed=11, count=8)
    for t in truths:
        score = score_document(t.document, t.invoice, extract((tmp_path / f"{t.document}.pdf").read_bytes()))
        if t.tags["scanned"]:
            assert score.correct <= 2  # only fields whose right answer is null can match
            assert score.items_predicted == 0
        else:
            assert score.exact, (t.document, t.tags["layout"], score.fields)
