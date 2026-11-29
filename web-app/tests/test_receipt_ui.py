"""Test receipt selection, review, and saving in a real browser."""

import base64
from threading import Thread

import pytest
from playwright.sync_api import expect
from werkzeug.serving import make_server

from app import app


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1Pe"
    "AAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC"
)

DRAFT = {
    "merchant": "CORNER DELI",
    "date": "2026-11-25",
    "subtotal_cents": None,
    "tax_cents": 153,
    "total_cents": 1875,
    "raw_text": "TOTAL 18.75",
}


@pytest.fixture(name="app_url")
def app_url_fixture():
    """Serve the application on an available local port."""
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def choose_image(page, name="receipt.png"):
    """Select a valid in-memory PNG."""
    page.locator("#receipt-file").set_input_files(
        {"name": name, "mimeType": "image/png", "buffer": PNG}
    )
    expect(page.locator("#preview")).to_be_visible()


def open_receipt(page, app_url):
    """Open the page and populate an editable draft."""
    page.goto(app_url)
    choose_image(page)
    page.evaluate("(receipt) => fillReviewForm(receipt)", DRAFT)


def capture_saves(page, replies):
    """Record requests and simulate save API responses."""
    calls = []

    def respond(route):
        calls.append(
            {
                "key": route.request.headers["idempotency-key"],
                "body": route.request.post_data_json,
            }
        )
        reply = replies[min(len(calls) - 1, len(replies) - 1)]

        if reply is None:
            route.abort("failed")
        else:
            status, body = reply
            route.fulfill(status=status, json=body)

    page.route("**/api/receipts", respond)
    return calls


@pytest.mark.parametrize(("tax", "expected_tax"), [("", None), ("0", 0)])
def test_saves_edited_values(page, app_url, tax, expected_tax):
    """Save corrections while preserving unknown and zero amounts."""
    calls = capture_saves(page, [(201, {"id": "receipt-1"})])
    open_receipt(page, app_url)

    page.locator('[name="merchant"]').fill("Edited Store")
    page.locator('[name="total"]').fill("12.34")
    page.locator('[name="tax"]').fill(tax)
    page.locator("#save-receipt").click()

    expect(page.locator("#review-message")).to_contain_text("Expense saved")
    assert calls[0]["body"]["merchant"] == "Edited Store"
    assert calls[0]["body"]["total_cents"] == 1234
    assert calls[0]["body"]["tax_cents"] == expected_tax
    assert calls[0]["body"]["subtotal_cents"] is None
    assert calls[0]["body"]["raw_text"] == DRAFT["raw_text"]
    expect(page.locator("#save-receipt")).to_be_disabled()


def test_rejection_preserves_edits(page, app_url):
    """Allow corrections after a definite validation rejection."""
    capture_saves(page, [(422, {"error": "Please correct the date."})])
    open_receipt(page, app_url)
    page.locator("#save-receipt").click()

    expect(page.locator("#review-message")).to_contain_text(
        "Please correct the date."
    )
    expect(page.locator('[name="total"]')).to_have_value("18.75")
    expect(page.locator('[name="total"]')).to_be_enabled()


def test_repeated_submissions_send_once(page, app_url):
    """Ignore another submission while saving or after success."""
    calls = capture_saves(page, [(201, {"id": "receipt-1"})])
    open_receipt(page, app_url)

    page.evaluate(
        """() => {
            const form = document.querySelector("#receipt-review");
            form.requestSubmit();
            form.requestSubmit();
        }"""
    )

    expect(page.locator("#review-message")).to_contain_text("Expense saved")
    assert len(calls) == 1


def test_retry_reuses_key_and_body(page, app_url):
    """Retry an uncertain save without creating a new operation."""
    calls = capture_saves(page, [None, (200, {"id": "receipt-1"})])
    open_receipt(page, app_url)
    page.locator("#save-receipt").click()

    expect(page.locator("#save-receipt")).to_have_text("Retry saving")
    expect(page.locator('[name="total"]')).to_be_disabled()
    expect(page.locator('[name="total"]')).to_have_value("18.75")

    page.locator("#save-receipt").click()

    expect(page.locator("#review-message")).to_contain_text("Expense saved")
    assert len(calls) == 2
    assert calls[0] == calls[1]


def test_new_image_clears_previous_details(page, app_url):
    """Keep information from one receipt out of another receipt."""
    open_receipt(page, app_url)
    choose_image(page, name="another-receipt.png")

    expect(page.locator('[name="merchant"]')).to_have_value("")
    expect(page.locator('[name="total"]')).to_have_value("")


@pytest.mark.parametrize(
    ("media_type", "data", "error"),
    [
        ("text/plain", b"text", "Choose a PNG or JPEG"),
        ("image/png", b"", "This file is empty"),
        ("image/png", b"x" * 5_000_001, "This image is too large"),
        ("image/png", b"broken image", "This image could not be opened"),
    ],
)
def test_invalid_images(page, app_url, media_type, data, error):
    """Reject invalid files before scanning or saving."""
    page.goto(app_url)
    page.locator("#receipt-file").set_input_files(
        {"name": "receipt.png", "mimeType": media_type, "buffer": data}
    )

    expect(page.locator("#message")).to_contain_text(error)
    expect(page.locator("#preview")).to_be_hidden()
    expect(page.locator("#save-receipt")).to_be_disabled()


@pytest.mark.parametrize("status", [200, 422, 503])
def test_scan_response(page, app_url, status):
    """Populate OCR results or display the service error."""
    payload = DRAFT if status == 200 else {"error": "Scanner unavailable."}
    page.route(
        "**/api/receipts/scan",
        lambda route: route.fulfill(status=status, json=payload),
    )

    page.goto(app_url)
    choose_image(page)
    page.locator("#scan-receipt").click()

    if status == 200:
        expect(page.locator('[name="merchant"]')).to_have_value("CORNER DELI")
        expect(page.locator('[name="total"]')).to_have_value("18.75")
    else:
        expect(page.locator("#message")).to_contain_text(
            "Scanner unavailable."
        )
        expect(page.locator("#preview")).to_be_visible()