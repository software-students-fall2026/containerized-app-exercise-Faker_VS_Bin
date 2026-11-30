"""Check the receipt page and its JavaScript through pytest-flask."""

from unittest.mock import Mock

import pytest
from flask import url_for

from app import app as receipt_app
from tests.helpers import signed_in_client


@pytest.fixture(name="app")
def app_fixture(monkeypatch):
    """Enable testing and restore the original configuration after each test."""
    monkeypatch.setitem(receipt_app.config, "TESTING", True)
    return receipt_app


@pytest.fixture(name="client")
def client_fixture(app):
    """Exercise private pages through an authenticated session."""
    return signed_in_client(app)


def test_receipt_page(client):
    """The page must render the image picker, review form, and script URL."""
    response = client.get("/")
    assert response.status_code == 200
    assert response.mimetype == "text/html"
    html = response.get_data(as_text=True)
    assert 'id="receipt-file"' in html
    assert 'id="receipt-review"' in html
    assert url_for("static", filename="upload.js") in html


def test_upload_script(client):
    """The JavaScript needed by the receipt page must be served successfully."""
    response = client.get(url_for("static", filename="upload.js"))
    assert response.status_code == 200
    assert response.mimetype in {"application/javascript", "text/javascript"}
    assert response.data.strip()


def test_dashboard_page(client, monkeypatch):
    """Keep the dashboard reachable with an empty receipt collection."""
    collection = Mock()
    collection.find.return_value = []
    monkeypatch.setitem(receipt_app.extensions, "receipts", collection)

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert b"Expense Dashboard" in response.data
