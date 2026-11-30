"""Test receipt uploads and OCR forwarding without running Tesseract."""

from unittest.mock import patch

import pytest
import requests

from tests.helpers import signed_in_client

from app import app


@pytest.fixture(name="client")
def scan_client(monkeypatch):
    """Configure an isolated test client."""
    monkeypatch.setitem(app.config, "TESTING", True)
    monkeypatch.setitem(app.config, "OCR_URL", "http://ocr.test/ocr")
    return signed_in_client(app)


@pytest.mark.parametrize(
    ("payload", "upstream_status", "expected"),
    [
        (
            {"merchant": "CORNER DELI", "total_cents": 1875},
            200,
            200,
        ),
        ({"error": "No text recognized."}, 422, 422),
        ([], 200, 502),
        (ValueError("Invalid JSON"), 200, 502),
    ],
)
def test_ocr_response(client, payload, upstream_status, expected):
    """Forward bytes and handle successful, failed, or malformed results."""
    image = b"\x89PNG\r\n\x1a\n"

    with patch("app.requests.post") as send:
        response = send.return_value.__enter__.return_value
        response.status_code = upstream_status

        if isinstance(payload, ValueError):
            response.json.side_effect = payload
        else:
            response.json.return_value = payload

        result = client.post(
            "/api/receipts/scan",
            data=image,
            content_type="image/png",
        )

        send.assert_called_once_with(
            "http://ocr.test/ocr",
            data=image,
            headers={"Content-Type": "image/png"},
            timeout=(3, 40),
            allow_redirects=False,
        )

    assert result.status_code == expected
    if expected in {200, 422}:
        assert result.json == payload
    else:
        assert result.json["error"]


@pytest.mark.parametrize(
    ("data", "media_type", "expected"),
    [
        (b"not an image", "text/plain", 415),
        (b"", "image/png", 400),
        (b"x" * 5_000_001, "image/png", 413),
    ],
)
def test_invalid_upload(client, data, media_type, expected):
    """Reject invalid uploads before contacting OCR."""
    with patch("app.requests.post") as send:
        result = client.post(
            "/api/receipts/scan",
            data=data,
            content_type=media_type,
        )

    assert result.status_code == expected
    assert result.json["error"]
    send.assert_not_called()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (requests.exceptions.Timeout(), 504),
        (requests.exceptions.ConnectionError(), 503),
    ],
)
def test_service_failure(client, error, expected):
    """Return useful errors when OCR cannot respond."""
    with patch("app.requests.post", side_effect=error):
        result = client.post(
            "/api/receipts/scan",
            data=b"image bytes",
            content_type="image/png",
        )

    assert result.status_code == expected
    assert result.json["error"]
