"""Test the monthly spending CSV download."""

from unittest.mock import Mock

from pymongo.errors import PyMongoError

from tests.helpers import signed_in_client

from app import create_app


def test_monthly_csv_groups_saved_receipts():
    """Export chronological totals in dollars and skip incomplete receipts."""
    collection = Mock()
    collection.find.return_value = [
        {"date": "2026-12-01", "total_cents": 325},
        {"date": "2026-11-03", "total_cents": 1250},
        {"date": "2026-11-18", "total_cents": 750},
        {"date": "2026-11-20"},
        {"date": "2026-11-31", "total_cents": 500},
    ]
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    page = client.get("/dashboard")
    assert 'href="/dashboard/monthly.csv"' in page.get_data(as_text=True)

    response = client.get("/dashboard/monthly.csv")
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert response.headers["Content-Disposition"] == (
        'attachment; filename="monthly-spending.csv"'
    )
    assert response.get_data(as_text=True).splitlines() == [
        "month,total_usd",
        "2026-11,20.00",
        "2026-12,3.25",
    ]


def test_monthly_csv_with_no_receipts():
    """Return just the CSV header when the collection is empty."""
    collection = Mock()
    collection.find.return_value = []
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard/monthly.csv")

    assert response.status_code == 200
    assert response.get_data(as_text=True).splitlines() == ["month,total_usd"]


def test_monthly_csv_when_database_is_unavailable():
    """Return a service error if receipt data cannot be read."""
    collection = Mock()
    collection.find.side_effect = PyMongoError("database unavailable")
    client = signed_in_client(create_app({"TESTING": True}, collection=collection))

    response = client.get("/dashboard/monthly.csv")

    assert response.status_code == 503
    assert response.get_json()["error"] == "Could not load receipts. Please try again."
