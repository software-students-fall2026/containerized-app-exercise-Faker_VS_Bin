"""Check MongoDB configuration and reviewed receipt validation."""

import pytest
from tests.helpers import signed_in_client

from app import app, create_app
from receipt_model import validate_receipt, valid_date


@pytest.fixture(name="receipt")
def receipt_fixture():
    """Provide a valid reviewed receipt."""
    return {"merchant": "  Deli  ", "date": "2026-11-25", "total_cents": 1875}


def test_existing_page():
    """Keep the upload page and static script available."""
    response = signed_in_client(app).get("/")
    assert response.status_code == 200
    assert b"Upload a receipt" in response.data
    assert signed_in_client(app).get("/static/upload.js").status_code == 200


def test_database_configuration(monkeypatch):
    """Read database settings from the environment without connecting eagerly."""
    monkeypatch.setenv("MONGO_URI", "mongodb://127.0.0.1:27187")
    monkeypatch.setenv("MONGO_DB", "foundation_test")
    configured = create_app()
    assert configured.config["MONGO_URI"] == "mongodb://127.0.0.1:27187"
    assert configured.extensions["receipts"].full_name == "foundation_test.receipts"
    assert signed_in_client(configured).get("/").status_code == 200
    configured.extensions["mongo_client"].close()


def test_collection_override():
    """Allow an isolated collection to be supplied by tests."""
    collection = object()
    configured = create_app({"TESTING": True}, collection=collection)
    assert configured.extensions["receipts"] is collection


def test_normalization(receipt):
    """Normalize reviewed fields without mutating caller data."""
    result = validate_receipt(receipt)
    assert result["merchant"] == "Deli"
    assert result["total_cents"] == 1875
    assert result["tax_cents"] is None
    assert result["subtotal_cents"] is None
    assert result["raw_text"] is None
    assert result["category"] == "other"
    assert receipt["merchant"] == "  Deli  "
    assert validate_receipt({"category": ""}, partial=True) == {"category": "other"}
    assert validate_receipt({"tax_cents": None}, partial=True) == {"tax_cents": None}
    assert validate_receipt({"raw_text": "OCR text"}, partial=True) == {
        "raw_text": "OCR text"
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("merchant", ""),
        ("merchant", None),
        ("merchant", "x" * 201),
        ("date", None),
        ("date", "2026-02-30"),
        ("date", "20261125"),
        ("total_cents", True),
        ("total_cents", 2.5),
        ("total_cents", -1),
        ("total_cents", 2**63),
        ("total_cents", None),
        ("tax_cents", "1"),
        ("subtotal_cents", False),
        ("category", []),
        ("category", "bad"),
        ("raw_text", 42),
        ("raw_text", "x" * 20001),
        ("_id", "chosen"),
        ("$set", {"merchant": "bad"}),
    ],
)
def test_rejects_invalid_values(receipt, field, value):
    """Reject invalid fields and values before database writes."""
    with pytest.raises(ValueError):
        validate_receipt({**receipt, field: value})


@pytest.mark.parametrize("body", [{}, [], None, "text", {"merchant": "Deli"}])
def test_rejects_missing_data(body):
    """Require an object with the minimum reviewed fields."""
    with pytest.raises(ValueError):
        validate_receipt(body)


def test_valid_calendar_date():
    """Accept a real leap-day date."""
    assert valid_date("2024-02-29") == "2024-02-29"
