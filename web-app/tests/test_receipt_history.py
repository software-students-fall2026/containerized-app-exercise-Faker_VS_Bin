"""Test saved receipt history, filtering, and pagination."""

from threading import Thread
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect
from werkzeug.serving import make_server

from app import create_app
from tests.helpers import sign_in_browser

RECEIPT = {
    "id": "receipt-1",
    "date": "2026-11-25",
    "merchant": "<b>Corner Deli</b>",
    "category": "food",
    "total_cents": 0,
}


@pytest.fixture(name="history_url")
def history_url_fixture(page):
    """Serve the dashboard without requiring a running database."""
    collection = Mock()
    collection.find.return_value = []
    application = create_app({"TESTING": True}, collection=collection)

    server = make_server("127.0.0.1", 0, application, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    sign_in_browser(page, application, f"http://127.0.0.1:{server.server_port}")

    try:
        yield f"http://127.0.0.1:{server.server_port}/dashboard"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_receipt_values_are_displayed_safely(page, history_url):
    """Display zero amounts and treat merchant content as plain text."""
    page.route(
        "**/api/receipts?*",
        lambda route: route.fulfill(json={"receipts": [RECEIPT]}),
    )

    page.goto(history_url)

    expect(page.locator("#history-rows tr")).to_have_count(1)
    expect(page.locator("#history-rows")).to_contain_text("<b>Corner Deli</b>")
    expect(page.locator("#history-rows b")).to_have_count(0)
    expect(page.locator("#history-rows")).to_contain_text("$0.00")
    expect(page.locator("#history-next")).to_be_disabled()


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (200, {"receipts": []}, "No saved receipts yet."),
        (503, {"error": "Database unavailable."}, "Database unavailable."),
    ],
)
def test_empty_and_failed_results(page, history_url, status, body, message):
    """Explain empty data and service failures without showing stale rows."""
    page.route(
        "**/api/receipts?*",
        lambda route: route.fulfill(status=status, json=body),
    )

    page.goto(history_url)

    expect(page.locator("#history-message")).to_have_text(message)
    expect(page.locator("#history-table")).to_be_hidden()
    expect(page.locator("#history-refresh")).to_be_enabled()


def test_category_change_returns_to_first_page(page, history_url):
    """Reset pagination when selecting a different category."""
    queries = []

    def respond(route):
        queries.append(parse_qs(urlsplit(route.request.url).query))
        route.fulfill(json={"receipts": [RECEIPT] * 11})

    page.route("**/api/receipts?*", respond)
    page.goto(history_url)

    expect(page.locator("#history-rows tr")).to_have_count(10)
    expect(page.locator("#history-next")).to_be_enabled()

    page.locator("#history-next").click()
    expect(page.locator("#history-range")).to_have_text("Showing 11–20")
    assert queries[-1]["offset"] == ["10"]

    page.locator("#history-category").select_option("food")
    expect(page.locator("#history-range")).to_have_text("Showing 1–10")

    assert queries[-1]["offset"] == ["0"]
    assert queries[-1]["category"] == ["food"]
    assert queries[-1]["limit"] == ["11"]


def test_refresh_recovers_from_failure(page, history_url):
    """Allow retrying after the service becomes available."""
    replies = iter(
        [
            (503, {"error": "Database unavailable."}),
            (200, {"receipts": [RECEIPT]}),
        ]
    )

    def respond(route):
        status, body = next(replies)
        route.fulfill(status=status, json=body)

    page.route("**/api/receipts?*", respond)
    page.goto(history_url)

    expect(page.locator("#history-message")).to_have_text("Database unavailable.")

    page.locator("#history-refresh").click()

    expect(page.locator("#history-rows tr")).to_have_count(1)
    expect(page.locator("#history-table")).to_be_visible()
