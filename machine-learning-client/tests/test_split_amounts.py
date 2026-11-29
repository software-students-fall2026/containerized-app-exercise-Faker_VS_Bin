"""Receipt summary layouts produced by line-oriented OCR."""

from pathlib import Path
from unittest.mock import patch

import pytest

from receipts.ocr import scan_receipt
from receipts.parser import parse_receipt


def test_itemized_receipt_with_wrapped_summary():
    """Each label can have its own following price, including a zero balance."""
    fields = parse_receipt(
        "CORNER DELI\n11/25/2026\nCoffee $6.25\nSandwich $10.97\n"
        "SUBTOTAL:\n$17.22\nSALES TAX (8.875%)\n$1.53\n"
        "TOTAL\n$18.75\nCASH\n$20.00\nCHANGE\n$1.25\nBalance Due\n$0.00"
    )
    assert fields["subtotal_cents"] == 1722
    assert fields["tax_cents"] == 153
    assert fields["total_cents"] == 1875


@pytest.mark.parametrize(
    ("label", "amount", "field", "cents"),
    [
        ("Sub - total:", "$ 1,234.50", "subtotal_cents", 123450),
        ("SubTotal", "-12.45", "subtotal_cents", -1245),
        ("Subtotal", "$0.00", "subtotal_cents", 0),
        ("TOTAL TAX", "0.00", "tax_cents", 0),
        ("TAX 8.875%", "$1.53", "tax_cents", 153),
        ("VAT (15%)", "$15.00", "tax_cents", 1500),
        ("Grand total", "$10.50", "total_cents", 1050),
        ("Total due", "$-2.50", "total_cents", -250),
        ("Amount due:", "8.10", "total_cents", 810),
        ("Balance due", "$0.00", "total_cents", 0),
    ],
)
def test_wrapped_labels_follow_single_line_money_rules(label, amount, field, cents):
    """Rates, commas, signs and zero use the existing integer-cent semantics."""
    wrapped = parse_receipt(f"{label}\n{amount}")
    inline = parse_receipt(f"{label} {amount}")
    assert wrapped[field] == inline[field] == cents


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_line_endings_and_leaders(newline):
    """Dot leaders are common on the right-aligned totals of printed receipts."""
    text = newline.join(["SUBTOTAL.....$9.00", "Tax: ....", "$0.72", "TOTAL....9.72"])
    fields = parse_receipt(text)
    assert (fields["subtotal_cents"], fields["tax_cents"], fields["total_cents"]) == (
        900,
        72,
        972,
    )


@pytest.mark.parametrize(
    "text",
    [
        "TOTAL\n\n$8.50",
        "TOTAL\n   \n$8.50",
        "TOTAL\f$8.50",
        "TOTAL\n-----\n$8.50",
        "TOTAL\nCoffee $8.50",
        "TOTAL\n$8.50 each",
        "TOTAL\n8.5%",
        "TOTAL\n$8..50",
        "TOTAL\n$8.50\n$9.50",
        "TOTAL\nTAX\n$8.50",
        "Subtotal:\nTAX\n$8.50\n$9.50",
        "Coffee\n$8.50\nCash\n$9.50",
        "$8.50\nTOTAL",
    ],
)
def test_ambiguous_or_unlabeled_prices_stay_unknown(text):
    """A neighboring price alone is insufficient to identify a summary field."""
    fields = parse_receipt(text)
    assert fields["total_cents"] is None
    assert fields["tax_cents"] is None
    assert fields["subtotal_cents"] is None


def test_conflicting_wrapped_total_does_not_fall_back_to_cash_balance():
    """Use the same conflict and precedence rules across both layouts."""
    fields = parse_receipt("TOTAL $8.50\nTOTAL\n$9.00\nBalance due\n$0.00")
    assert fields["total_cents"] is None
    assert parse_receipt("TOTAL $8.50\nTOTAL\n$8.50")["total_cents"] == 850


def test_dotted_labels_do_not_become_merchant_names():
    """A cropped summary may start on a label rather than a merchant."""
    result = parse_receipt("Subtotal....\n$8.00\nTax....\n$0.50\nTotal....\n$8.50")
    assert result["merchant"] is None
    assert result["total_cents"] == 850
    assert parse_receipt("Books...\nTotal....8.50")["merchant"] == "Books..."


def test_page_break_preserves_other_printed_fields():
    """A missing total on page one cannot borrow an amount from the next page."""
    fields = parse_receipt("Subtotal\n$8.00\nTotal:\f$8.50\nTax\n$0.50")
    assert fields["total_cents"] is None
    assert fields["subtotal_cents"] == 800
    assert fields["tax_cents"] == 50


def test_real_image_with_amounts_below_labels():
    """Scan pixels through Tesseract and recover the three amounts for review."""
    sample = Path(__file__).parent / "fixtures" / "split-summary.png"
    fields = scan_receipt(sample)
    assert fields["merchant"] == "NORTH MARKET"
    assert fields["subtotal_cents"] == 1000
    assert fields["tax_cents"] == 80
    assert fields["total_cents"] == 1080


def test_explicit_amount_after_ambiguous_column():
    """An ambiguous block does not prevent a later clearly printed total."""
    fields = parse_receipt("Subtotal\nTax\n$8.00\n$0.50\nTOTAL ... $8.50")
    assert fields["subtotal_cents"] is None
    assert fields["tax_cents"] is None
    assert fields["total_cents"] == 850


def test_scan_keeps_original_lines_for_review():
    """The API and CLI both expose the original OCR text alongside normalized cents."""
    raw = "Corner Deli\n11/25/2026\nSubtotal....\n8.00\nTax\n0.50\nTOTAL\n8.50"
    with patch("receipts.ocr.extract_text", return_value=raw):
        draft = scan_receipt("receipt.png")
    assert draft["raw_text"] == raw
    assert draft["merchant"] == "Corner Deli"
    assert draft["subtotal_cents"] == 800
    assert draft["tax_cents"] == 50
    assert draft["total_cents"] == 850
