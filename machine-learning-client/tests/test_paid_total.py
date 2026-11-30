"""Restaurant receipt totals before and after a tip is added."""

from pathlib import Path

import pytest

from receipts.ocr import scan_receipt
from receipts.parser import parse_receipt


@pytest.mark.parametrize(
    "summary",
    [
        "TOTAL $18.75\nTIP $3.00\nTOTAL PAID $21.75",
        "TOTAL BEFORE TIP $18.75\nTIP $3.00\nTOTAL PAID $21.75\nBALANCE DUE $0.00",
        "Total paid: $21.75\nTotal $18.75\nAmount due $0.00",
        "TOTAL $18.75\ntotal paid.....\n$21.75",
        "TOTAL PAID $21.75\nTOTAL $18.75\nTotal Paid\n$21.75",
    ],
)
def test_printed_paid_total_takes_priority(summary):
    """Use the amount charged regardless of the order or layout of the labels."""
    assert parse_receipt(summary)["total_cents"] == 2175


def test_conflicting_payments_need_review():
    """A regular total or a zero balance cannot settle conflicting paid totals."""
    summary = "TOTAL PAID $18.75\nTotal paid\n$21.75\nTOTAL $18.75\nBalance due $0.00"
    assert parse_receipt(summary)["total_cents"] is None


@pytest.mark.parametrize(
    "footer",
    [
        "TIP ______\nTOTAL PAID ______",
        "SUGGESTED TIP 20% $3.75\nTOTAL WITH TIP $22.50",
        "Suggested total paid $22.50",
        "CASH PAID $20.00\nCHANGE $1.25",
        "TOTAL PAID\n\n$21.75",
        "TOTAL PAID\nTAX\n$21.75",
    ],
)
def test_receipt_without_a_clear_paid_amount_keeps_its_total(footer):
    """A suggestion, blank line or unrelated payment cannot change the expense."""
    assert parse_receipt(f"TOTAL $18.75\n{footer}")["total_cents"] == 1875


def test_suggestion_without_a_purchase_total_stays_unknown():
    """Suggested gratuities are never used to calculate a purchase amount."""
    text = "SUBTOTAL $17.22\nTAX $1.53\nSuggested tip $3.00"
    assert parse_receipt(text)["total_cents"] is None


def test_zero_paid_is_a_known_amount():
    """A fully credited purchase can have an explicitly printed zero payment."""
    assert parse_receipt("TOTAL $18.75\nTOTAL PAID $0.00")["total_cents"] == 0


def test_paid_label_is_not_a_merchant_on_a_cropped_receipt():
    """A cropped payment section may start with a label on its own line."""
    fields = parse_receipt("TOTAL PAID:\n$21.75")
    assert fields["total_cents"] == 2175
    assert fields["merchant"] is None


def test_tipped_receipt_image():
    """Read the settled amount from pixels while preserving the other OCR fields."""
    sample = Path(__file__).parent / "fixtures" / "harbor-cafe-tip.png"
    fields = scan_receipt(sample)

    assert fields["merchant"] == "HARBOR CAFE"
    assert fields["date"] == "2026-11-29"
    assert fields["subtotal_cents"] == 1722
    assert fields["tax_cents"] == 153
    assert fields["total_cents"] == 2175
    assert "TOTAL PAID" in fields["raw_text"]
