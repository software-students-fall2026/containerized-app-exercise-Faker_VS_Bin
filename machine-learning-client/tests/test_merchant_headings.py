"""Regression cases for prices and unit numbers in receipt headers."""

import pytest

from receipts.parser import parse_receipt


def test_decimal_store_name_and_sale_amount_are_both_preserved():
    """A decimal in the first line is not necessarily a price."""
    fields = parse_receipt("5.11 Tactical\n11/25/2026\nTOTAL $10.00")
    assert fields["merchant"] == "5.11 Tactical"
    assert fields["date"] == "2026-11-25"
    assert fields["total_cents"] == 1000


@pytest.mark.parametrize(
    "first_item",
    ["Bagel 3.25", "$3.25 Bagel", "5.11 Tactical Socks 12.00", "5.11", "Qty Price"],
)
def test_item_rows_still_end_the_header(first_item):
    """An amount on its own or a priced item ends the merchant search."""
    assert parse_receipt(f"{first_item}\nSome Brand\nTOTAL $12.00")["merchant"] is None


@pytest.mark.parametrize(
    "unit",
    ["Suite 200", "STE. #200", "Unit B", "Apt 2-A", "Floor 3", "Room 102B"],
)
def test_skip_address_continuation_lines(unit):
    """The printed store name can follow a two-line address or be missing."""
    header = f"123 Main St\n{unit}\n"
    sale = "11/25/2026\nTOTAL $10.00"
    assert parse_receipt(header + "Corner Deli\n" + sale)["merchant"] == "Corner Deli"
    assert parse_receipt(header + sale)["merchant"] is None


@pytest.mark.parametrize(
    "merchant", ["Suite Life Books", "Unit Coffee", "Floor & Decor"]
)
def test_names_that_start_with_an_address_word(merchant):
    """An address designator alone is insufficient to reject a store name."""
    assert parse_receipt(f"{merchant}\nTOTAL 12.50")["merchant"] == merchant


def test_explicit_merchant_label_can_name_a_unit():
    """An explicit label is stronger evidence than an address-like spelling."""
    assert parse_receipt("123 Main St\nStore: Suite 200")["merchant"] == "Suite 200"
