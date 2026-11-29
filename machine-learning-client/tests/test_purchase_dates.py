"""Date formats and competing dates on scanned US receipts."""

import pytest

from receipts.parser import parse_receipt


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("11/25/2026", "2026-11-25"),
        ("2026-11-25", "2026-11-25"),
        ("3/4/26", "2026-03-04"),
        ("3-4-2026", "2026-03-04"),
        ("12-31-99", "1999-12-31"),
        ("1/1/69", "1969-01-01"),
        ("12/31/68", "2068-12-31"),
        ("Wednesday, Nov. 25, 2026 12:30 PM", "2026-11-25"),
        ("SEPT 7 2026", "2026-09-07"),
        ("25 NOVEMBER 2026", "2026-11-25"),
        ("29 Feb. 2024", "2024-02-29"),
        ("May     2,   2026", "2026-05-02"),
    ],
)
def test_supported_purchase_dates(printed, expected):
    """All supported formats use the existing ISO output field."""
    result = parse_receipt(f"Corner Deli\n{printed}\nTOTAL $12.00")
    assert result["date"] == expected
    assert result["merchant"] == "Corner Deli"
    assert result["total_cents"] == 1200


@pytest.mark.parametrize(
    "printed",
    [
        "February 29, 2025",
        "11/31/26",
        "31/01/2026",
        "2026-13-01",
        "Feb 11",
        "3/4-26",
        "Order #A11/25/26X",
        "11/25/26/99",
        "Coupon expires 12/31/2026",
        "Return by:\nDec 15, 2026",
        "Delivery date 12/2/26",
        "EXPIRY: 12/25/26",
        "Return by date: 12/25/26",
    ],
)
def test_invalid_incomplete_or_unrelated_dates_stay_blank(printed):
    """Keep partial dates, IDs and deadlines out of the purchase field."""
    assert parse_receipt(printed)["date"] is None


def test_ignore_invalid_date_before_valid_candidate():
    """A calendar error does not hide a later valid date on the receipt."""
    assert parse_receipt("02/30/26\nNovember 25, 2026")["date"] == "2026-11-25"


@pytest.mark.parametrize(
    "printed",
    [
        "Return by Dec 25, 2026\nTransaction date 11/25/26",
        "Return by Dec 25, 2026  Sale date: Nov 25, 2026",
        "Sale date: 11/25/26  Expires: 12/25/26",
        "12/01/26\nPurchase date:\nNov. 25, 2026",
        "DATE: 11/25/26\n12/01/26",
        "Date: 11/23/26\nDate of sale: 11/25/26",
        "Expires:\n12/25/26\n11/25/26",
    ],
)
def test_prefer_purchase_date_over_other_dates(printed):
    """Labels apply in reading order and may be printed above their value."""
    assert parse_receipt(printed)["date"] == "2026-11-25"


def test_conflicting_dates_need_review():
    """Two equally plausible purchases cannot supply a reliable single date."""
    assert parse_receipt("11/25/26\n11/26/26")["date"] is None
    assert parse_receipt("Sale date 11/25/26\nPurchase date 11/26/26")["date"] is None
    assert parse_receipt("11/25/26\nNov 25, 2026")["date"] == "2026-11-25"


def test_labels_do_not_leak_past_the_next_line():
    """A header line between the expiry label and a date ends that label."""
    assert parse_receipt("Expires:\nCorner Deli\n11/25/26")["date"] == "2026-11-25"


def test_date_only_header_does_not_create_a_merchant():
    """Named months and short dates also mark the end of the merchant header."""
    for text in ("Mar 4, 2026", "3/4/26", "Purchase date:\n11/25/26"):
        assert parse_receipt(f"{text}\nBagel\nTOTAL $3.00")["merchant"] is None
