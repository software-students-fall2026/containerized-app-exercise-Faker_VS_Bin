"""Keep OCR forwarding and its upload limit when adding database configuration."""

from unittest.mock import patch

import pytest

from tests.helpers import signed_in_client

from app import create_app


@pytest.mark.parametrize("size", [65_537, 1_000_000, 5_000_000])
def test_scan_accepts_uploads_above_old_json_limit(size):
    """Images above 64 KiB and through exactly 5 MB must reach OCR."""
    application = create_app(
        {"TESTING": True, "OCR_URL": "http://ocr.test/ocr"}, collection=object()
    )
    image = b"\x89PNG\r\n\x1a\n" + b"x" * (size - 8)
    payload = {"merchant": "Shop", "total_cents": 1875}
    with patch("app.requests.post") as send:
        upstream = send.return_value.__enter__.return_value
        upstream.status_code = 200
        upstream.json.return_value = payload
        response = signed_in_client(application).post(
            "/api/receipts/scan", data=image, content_type="image/png"
        )
        assert response.status_code == 200
        assert response.json == payload
        assert send.call_count == 1
        assert send.call_args.args == ("http://ocr.test/ocr",)
        assert send.call_args.kwargs["data"] == image


def test_scan_rejects_upload_above_five_megabytes():
    """An oversized request returns the existing JSON error without OCR work."""
    application = create_app({"TESTING": True}, collection=object())
    with patch("app.requests.post") as send:
        response = signed_in_client(application).post(
            "/api/receipts/scan", data=b"x" * 5_000_001, content_type="image/jpeg"
        )
        assert response.status_code == 413
        assert response.json == {"error": "The image exceeds 5 MB."}
        send.assert_not_called()


def test_factory_preserves_ocr_environment_settings(monkeypatch):
    """Application instances use their own OCR configuration with a 5 MB default."""
    monkeypatch.setenv("OCR_URL", "http://ocr-env.test/ocr")
    application = create_app(collection=object())
    assert application.config["OCR_URL"] == "http://ocr-env.test/ocr"
    assert application.config["MAX_CONTENT_LENGTH"] == 5_000_000
    overridden = create_app(
        {"OCR_URL": "http://ocr-other.test/ocr"}, collection=object()
    )
    assert overridden.config["OCR_URL"] == "http://ocr-other.test/ocr"
    assert application.config["OCR_URL"] == "http://ocr-env.test/ocr"
