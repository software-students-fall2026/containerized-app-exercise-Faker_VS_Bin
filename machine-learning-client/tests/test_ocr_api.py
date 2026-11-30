"""Exercise the HTTP contract used by the receipt upload page."""

from io import BytesIO
import json
from pathlib import Path
from unittest.mock import Mock, patch
from wsgiref.util import setup_testing_defaults

import pytest
from pymongo.errors import ServerSelectionTimeoutError

from receipts.api import MAX_IMAGE_BYTES, application, main
from receipts.ocr import (
    IMAGE_SIGNATURES,
    EngineUnavailable,
    ReceiptOCRError,
    ScanTimeout,
)

SAMPLE = Path(__file__).parent / "fixtures" / "corner-deli.png"


def request(data=b"", **overrides):
    """Call the WSGI app with the same body and headers as an HTTP upload."""
    environ = {}
    setup_testing_defaults(environ)
    environ.update(
        PATH_INFO="/ocr",
        REQUEST_METHOD="POST",
        CONTENT_TYPE="image/png",
        CONTENT_LENGTH=str(len(data)),
    )
    environ["wsgi.input"] = BytesIO(data)
    environ.update(overrides)
    start_response = Mock()
    body = b"".join(application(environ, start_response))
    status, headers = start_response.call_args.args
    headers = dict(headers)
    assert headers["Content-Type"] == "application/json"
    assert headers["Cache-Control"] == "no-store"
    if environ["REQUEST_METHOD"] != "HEAD":
        assert int(headers["Content-Length"]) == len(body)
    else:
        assert body == b""
    return int(status[:3]), headers, json.loads(body or b"{}")


def test_scan_real_receipt():
    """A real upload returns the editable fields as well as Tesseract output."""
    status, _, result = request(SAMPLE.read_bytes())
    assert status == 200
    assert "CORNER DELI" in result.pop("raw_text")
    assert result == {
        "merchant": "CORNER DELI",
        "date": "2026-11-25",
        "subtotal_cents": 1722,
        "tax_cents": 153,
        "total_cents": 1875,
    }


@pytest.mark.parametrize(
    ("data", "overrides", "expected"),
    [
        (b"", {}, 400),
        (b"x", {"CONTENT_LENGTH": ""}, 411),
        (b"x", {"CONTENT_LENGTH": "-3"}, 400),
        (b"x", {"CONTENT_LENGTH": "1.0"}, 400),
        (b"x", {"CONTENT_LENGTH": str(MAX_IMAGE_BYTES + 1)}, 413),
        (b"x", {"CONTENT_LENGTH": "9" * 100}, 413),
        (b"x", {"CONTENT_LENGTH": "2"}, 400),
        (b"x", {"CONTENT_TYPE": "text/plain"}, 415),
        (b"x", {}, 415),
        (IMAGE_SIGNATURES["image/jpeg"], {"CONTENT_TYPE": "image/png"}, 415),
        (b"x", {"PATH_INFO": "/missing"}, 404),
    ],
)
def test_reject_invalid_request_before_ocr(data, overrides, expected):
    """Invalid, oversized, truncated and mismatched uploads never reach OCR."""
    with patch("receipts.api.scan_receipt") as scan:
        status, _, body = request(data, **overrides)
    assert status == expected
    assert body["error"]
    scan.assert_not_called()


def test_wrong_methods_advertise_post():
    """A caller can discover the expected method without uploading an image."""
    for method in ("GET", "HEAD", "PUT"):
        status, headers, result = request(REQUEST_METHOD=method)
        assert status == 405
        assert headers["Allow"] == "POST"
        if method == "HEAD":
            assert result == {}


def test_jpeg_at_exact_limit():
    """Forward the original bytes and remove the temporary image after OCR."""
    header = IMAGE_SIGNATURES["image/jpeg"]
    data = header.ljust(MAX_IMAGE_BYTES, b"X")
    with patch("receipts.api.scan_receipt") as scan:
        scan.side_effect = lambda image: {"size": len(image.read_bytes())}
        status, _, result = request(data, CONTENT_TYPE="image/jpeg")
    assert status == 200
    assert result["size"] == MAX_IMAGE_BYTES
    assert not scan.call_args.args[0].exists()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (ReceiptOCRError("No text recognized."), 422),
        (EngineUnavailable("Missing binary"), 503),
        (ScanTimeout("Scan timed out"), 504),
        (OSError("local details"), 500),
        (ServerSelectionTimeoutError("private hostname"), 503),
    ],
)
def test_scanner_failure_cleans_up(error, expected):
    """Errors use JSON and still remove uploaded receipt data."""
    with patch("receipts.api.scan_receipt", side_effect=error) as scan:
        status, _, body = request(IMAGE_SIGNATURES["image/png"])
    assert status == expected
    assert body["error"]
    assert "local details" not in body["error"]
    assert "private hostname" not in body["error"]
    assert not scan.call_args.args[0].exists()


def test_server_startup():
    """The container can select its bind address and port."""
    with patch("sys.argv", ["api", "--host", "0.0.0.0", "--port", "8090"]):
        with patch("receipts.api.make_server") as server:
            main()
    server.assert_called_once_with("0.0.0.0", 8090, application)
    server.return_value.__enter__.return_value.serve_forever.assert_called_once()
