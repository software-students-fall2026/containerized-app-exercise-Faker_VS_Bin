"""Test the expense dashboard."""

import re
from unittest.mock import Mock

from pymongo.errors import PyMongoError

from tests.helpers import signed_in_client

from app import create_app


def test_dashboard_groups_receipts_by_month():
    """Show the correct total for each month and skip incomplete receipts."""
    collection = Mock()
    collection.find.return_value = [
        {"date": "2026-12-01", "total_cents": 325},
        {"date": "2026-11-02", "total_cents": 1240},
        {"date": "2026-11-17", "total_cents": 760},
        {"date": "2026-11-20"},
        {"date": "2026-11-31", "total_cents": 500},
    ]
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    rows = re.findall(r"<td>([^<]+)</td>\s*<td>([^<]+)</td>", html)
    assert rows == [("2026-11", "$20.00"), ("2026-12", "$3.25")]


def test_dashboard_with_no_receipts():
    """Show the empty state when there are no saved receipts."""
    collection = Mock()
    collection.find.return_value = []
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert "No saved receipts yet." in response.get_data(as_text=True)


def test_dashboard_when_database_is_unavailable():
    """Show a readable error when MongoDB is unavailable."""
    collection = Mock()
    collection.find.side_effect = PyMongoError("Database unavailable")
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard")

    assert response.status_code == 503
    assert "Could not load receipts." in response.get_data(as_text=True)


def test_dashboard_shows_spending_by_category():
    """Sum each category and scale the bars to the largest total."""
    collection = Mock()
    collection.find.return_value = [
        {"date": "2026-11-02", "total_cents": 1240, "category": "food"},
        {"date": "2026-11-17", "total_cents": 760, "category": "transport"},
        {"date": "2026-12-01", "total_cents": 325, "category": "food"},
        {"date": "2026-12-05", "total_cents": 450, "category": "shopping"},
        {"date": "2026-12-06", "total_cents": 200},
    ]
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Spending by category" in html

    labels = re.findall(r"<span>([^<]+)</span>\s*<span>([^<]+)</span>", html)
    assert labels == [
        ("Food", "$15.65"),
        ("Transport", "$7.60"),
        ("Shopping", "$4.50"),
        ("Other", "$2.00"),
    ]

    bars = re.findall(r'<meter min="0" max="(\d+)" value="(\d+)"', html)
    assert bars == [
        ("1565", "1565"),
        ("1565", "760"),
        ("1565", "450"),
        ("1565", "200"),
    ]


def test_dashboard_shows_zero_spending():
    """Keep zero-dollar receipts visible with a valid chart scale."""
    collection = Mock()
    collection.find.return_value = [
        {"date": "2026-11-02", "total_cents": 0, "category": "food"},
    ]
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "<span>$0.00</span>" in html
    assert '<meter min="0" max="1" value="0"' in html
    assert 'class="monthly-bar-fill" style="width: 0.0%"' in html


def test_dashboard_filters_category_chart_by_month():
    """Keep every month in the table and show categories for the selected month."""
    collection = Mock()
    collection.find.return_value = [
        {"date": "2026-11-02", "total_cents": 1240, "category": "food"},
        {"date": "2026-12-01", "total_cents": 760, "category": "transport"},
    ]
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard?month=2026-11")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    months = re.findall(r"<td>([^<]+)</td>\s*<td>([^<]+)</td>", html)
    categories = re.findall(r"<span>([^<]+)</span>\s*<span>([^<]+)</span>", html)
    assert months == [("2026-11", "$12.40"), ("2026-12", "$7.60")]
    assert categories == [("Food", "$12.40")]
    assert '<option value="2026-11" selected>' in html


def test_dashboard_filter_shows_empty_month():
    """Explain an empty selection while keeping the monthly history visible."""
    collection = Mock()
    collection.find.return_value = [
        {"date": "2026-11-02", "total_cents": 1240, "category": "food"},
    ]
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard?month=2027-01")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "No saved receipts for 2027-01." in html
    assert '<option value="2027-01" selected>' in html
    assert "<td>2026-11</td>" in html
    assert "<meter " not in html


def test_dashboard_rejects_invalid_month():
    """Reject an invalid calendar month before querying MongoDB."""
    collection = Mock()
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard?month=2026-13")

    assert response.status_code == 400
    assert "Choose a month in YYYY-MM format." in response.get_data(as_text=True)
    collection.find.assert_not_called()


def test_dashboard_monthly_bars_use_largest_month_as_scale():
    """Compare each month's spending with the highest monthly total."""
    collection = Mock()
    collection.find.return_value = [
        {"date": "2026-12-08", "total_cents": 2000},
        {"date": "2026-11-02", "total_cents": 200},
        {"date": "2026-11-17", "total_cents": 300},
    ]
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    pattern = r'class="monthly-bar-fill" style="width: ([0-9.]+)%"'
    assert re.findall(pattern, html) == ["25.0", "100.0"]
