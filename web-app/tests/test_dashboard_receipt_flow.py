"""Check that receipt API changes appear in the expense dashboard."""

import re
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from bson import ObjectId

from tests.helpers import signed_in_client

from app import create_app


@pytest.fixture(name="dashboard_client")
def dashboard_client_fixture():
    """Let the receipt API and dashboard share the same in-memory receipts."""
    documents = {}
    collection = Mock()

    def insert_receipt(document):
        identifier = ObjectId()
        documents[identifier] = {**document, "_id": identifier}
        return SimpleNamespace(inserted_id=identifier)

    def update_receipt(selector, update, **_options):
        document = documents.get(selector["_id"])
        if document is None:
            return None
        document.update(update["$set"])
        return document.copy()

    def delete_receipt(selector):
        document = documents.pop(selector["_id"], None)
        return SimpleNamespace(deleted_count=int(document is not None))

    collection.insert_one.side_effect = insert_receipt
    collection.find_one_and_update.side_effect = update_receipt
    collection.delete_one.side_effect = delete_receipt
    collection.find.side_effect = lambda _query, _projection: list(documents.values())

    return signed_in_client(create_app({"TESTING": True}, collection=collection))


def save_receipt(client, merchant, date, total_cents, category):
    """Create a receipt through the API and return its resource URL."""
    response = client.post(
        "/api/receipts",
        json={
            "merchant": merchant,
            "date": date,
            "total_cents": total_cents,
            "category": category,
        },
    )
    assert response.status_code == 201
    return response.headers["Location"]


def dashboard_totals(client):
    """Read the monthly rows and category amounts shown on the dashboard."""
    response = client.get("/dashboard")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    months = re.findall(r"<td>([^<]+)</td>\s*<td>([^<]+)</td>", html)
    categories = re.findall(r"<span>([^<]+)</span>\s*<span>([^<]+)</span>", html)
    return months, categories


def test_saved_receipts_appear_in_dashboard(dashboard_client):
    """New receipts contribute to their own months and categories."""
    assert dashboard_totals(dashboard_client) == ([], [])

    save_receipt(dashboard_client, "Cafe", "2026-11-25", 1875, "food")
    save_receipt(dashboard_client, "Transit", "2026-12-01", 725, "transport")

    months, categories = dashboard_totals(dashboard_client)
    assert months == [("2026-11", "$18.75"), ("2026-12", "$7.25")]
    assert categories == [("Food", "$18.75"), ("Transport", "$7.25")]


def test_edited_receipt_updates_dashboard(dashboard_client):
    """Moving a receipt to a new month and category replaces its old totals."""
    location = save_receipt(
        dashboard_client, "Corner Store", "2026-11-25", 1875, "food"
    )
    assert dashboard_totals(dashboard_client) == (
        [("2026-11", "$18.75")],
        [("Food", "$18.75")],
    )

    response = dashboard_client.patch(
        location,
        json={"date": "2026-12-01", "total_cents": 900, "category": "shopping"},
    )

    assert response.status_code == 200
    assert dashboard_totals(dashboard_client) == (
        [("2026-12", "$9.00")],
        [("Shopping", "$9.00")],
    )


def test_deleted_receipt_is_removed_from_dashboard(dashboard_client):
    """Deleting a receipt subtracts that expense while keeping other receipts."""
    cafe = save_receipt(dashboard_client, "Cafe", "2026-11-25", 1875, "food")
    transit = save_receipt(dashboard_client, "Transit", "2026-11-26", 725, "transport")

    assert dashboard_totals(dashboard_client)[0] == [("2026-11", "$26.00")]

    assert dashboard_client.delete(cafe).status_code == 204
    assert dashboard_totals(dashboard_client) == (
        [("2026-11", "$7.25")],
        [("Transport", "$7.25")],
    )

    assert dashboard_client.delete(transit).status_code == 204
    response = dashboard_client.get("/dashboard")
    assert response.status_code == 200
    assert b"No saved receipts yet." in response.data


def monthly_csv_rows(client):
    """Read the current monthly export through the Flask route."""
    response = client.get("/dashboard/monthly.csv")
    assert response.status_code == 200
    return response.get_data(as_text=True).splitlines()


def test_category_filter_keeps_full_monthly_csv(dashboard_client):
    """The selected month narrows categories while the export keeps all months."""
    save_receipt(dashboard_client, "Cafe", "2026-11-25", 1875, "food")
    save_receipt(dashboard_client, "Transit", "2026-12-01", 725, "transport")

    dashboard = dashboard_client.get("/dashboard", query_string={"month": "2026-11"})

    assert dashboard.status_code == 200
    page = dashboard.get_data(as_text=True)
    assert "<span>Food</span>" in page
    assert "<span>Transport</span>" not in page
    assert 'href="/dashboard/monthly.csv"' in page
    assert monthly_csv_rows(dashboard_client) == [
        "month,total_usd",
        "2026-11,18.75",
        "2026-12,7.25",
    ]


def test_edited_receipt_moves_between_csv_months(dashboard_client):
    """A date and amount edit updates both months in the next export."""
    receipt = save_receipt(dashboard_client, "Cafe", "2026-11-25", 1875, "food")
    save_receipt(dashboard_client, "Transit", "2026-11-26", 725, "transport")

    assert monthly_csv_rows(dashboard_client) == ["month,total_usd", "2026-11,26.00"]

    edit = dashboard_client.patch(
        receipt, json={"date": "2026-12-01", "total_cents": 900}
    )

    assert edit.status_code == 200
    assert monthly_csv_rows(dashboard_client) == [
        "month,total_usd",
        "2026-11,7.25",
        "2026-12,9.00",
    ]


def test_deleting_last_receipt_clears_monthly_csv(dashboard_client):
    """Remove the final month from the export after its only receipt is deleted."""
    receipt = save_receipt(dashboard_client, "Transit", "2026-12-01", 725, "transport")

    assert monthly_csv_rows(dashboard_client) == ["month,total_usd", "2026-12,7.25"]
    assert dashboard_client.delete(receipt).status_code == 204
    assert monthly_csv_rows(dashboard_client) == ["month,total_usd"]
