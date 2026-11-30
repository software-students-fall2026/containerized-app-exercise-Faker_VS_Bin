"""Check how expense reports handle stored receipt edge cases."""

import re
from unittest.mock import Mock

import pytest
from bson.int64 import Int64
from pymongo.errors import PyMongoError

from tests.helpers import signed_in_client

from app import create_app


def test_reports_keep_exact_totals_for_the_same_month_in_different_years():
    """Group by month and year while preserving exact integer-cent totals."""
    collection = Mock()
    collection.find.return_value = [
        {"date": "2026-11-15", "total_cents": Int64(2**63 - 1)},
        {"date": "2025-11-30", "total_cents": 1999},
        {"date": "2026-11-01", "total_cents": 25},
        {"date": "2025-11-01", "total_cents": 1},
    ]
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    rows = re.findall(
        r"<td>([^<]+)</td>\s*<td>([^<]+)</td>", dashboard.get_data(as_text=True)
    )
    assert rows == [
        ("2025-11", "$20.00"),
        ("2026-11", "$92233720368547758.32"),
    ]

    export = client.get("/dashboard/monthly.csv")
    assert export.status_code == 200
    assert export.get_data(as_text=True).splitlines() == [
        "month,total_usd",
        "2025-11,20.00",
        "2026-11,92233720368547758.32",
    ]


@pytest.mark.parametrize("bad_amount", [True, -5, "500", 12.5, None])
def test_dashboard_skips_invalid_amounts_in_stored_receipts(bad_amount):
    """Exclude malformed amounts from both the monthly and category summaries."""
    collection = Mock()
    collection.find.return_value = [
        {"date": "2026-11-01", "total_cents": 515, "category": "food"},
        {"date": "2026-11-02", "total_cents": bad_amount, "category": "shopping"},
    ]
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    dashboard = client.get("/dashboard")

    assert dashboard.status_code == 200
    html = dashboard.get_data(as_text=True)
    assert "<td>$5.15</td>" in html
    assert "<span>$5.15</span>" in html
    assert "<span>Shopping</span>" not in html


def interrupted_receipts():
    """Yield one receipt before simulating a MongoDB cursor failure."""
    yield {"date": "2026-11-01", "total_cents": 515, "category": "food"}
    raise PyMongoError("Receipt cursor was interrupted")


@pytest.mark.parametrize("path", ["/dashboard", "/dashboard/monthly.csv"])
def test_reports_do_not_return_partial_totals_on_cursor_failure(path):
    """Return a service error if MongoDB stops partway through a report."""
    collection = Mock()
    collection.find.return_value = interrupted_receipts()
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get(path)

    assert response.status_code == 503
    body = response.get_data(as_text=True)
    assert "Could not load receipts." in body
    assert "2026-11" not in body
