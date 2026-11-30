"""Verify OCR analysis is saved without creating expense records."""

from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from pymongo.errors import ServerSelectionTimeoutError

from receipts.ocr import main, scan_receipt
from receipts.storage import save_scan


def test_standalone_scan_without_database(monkeypatch):
    """No URI keeps standalone recognition independent of MongoDB."""
    monkeypatch.delenv("MONGO_URI", raising=False)
    with patch("receipts.storage.MongoClient") as mongo:
        save_scan({"raw_text": "TOTAL 1.00"})
    mongo.assert_not_called()


@pytest.mark.parametrize("database", [None, "custom_receipts"])
def test_saves_analysis_to_scan_collection(monkeypatch, database):
    """Keep fields and UTC time in ocr_scans without mutating the response."""
    monkeypatch.setenv("MONGO_URI", "mongodb://mongodb:27017")
    monkeypatch.delenv("MONGO_DB", raising=False)
    if database:
        monkeypatch.setenv("MONGO_DB", database)
    result = {"raw_text": "TOTAL 1.00", "total_cents": 100, "date": None}
    before = datetime.now(timezone.utc)
    with patch("receipts.storage.MongoClient") as mongo:
        save_scan(result)
    mongo.assert_called_once_with(
        "mongodb://mongodb:27017",
        serverSelectionTimeoutMS=3000,
        connectTimeoutMS=3000,
        socketTimeoutMS=5000,
    )
    client = mongo.return_value.__enter__.return_value
    client.__getitem__.assert_called_once_with(database or "receipt_tracker")
    selected = client.__getitem__.return_value
    selected.__getitem__.assert_called_once_with("ocr_scans")
    record = selected.__getitem__.return_value.insert_one.call_args.args[0]
    assert {
        key: value for key, value in record.items() if key != "scanned_at"
    } == result
    assert before <= record["scanned_at"] <= datetime.now(timezone.utc)
    assert "scanned_at" not in result
    mongo.return_value.__exit__.assert_called_once()


def test_scan_calls_storage_after_recognition():
    """Both HTTP and CLI use this shared recognition-and-storage path."""
    with patch("receipts.ocr.extract_text", return_value="TOTAL 1.00"):
        with patch("receipts.ocr.save_scan") as save:
            result = scan_receipt("receipt.png")
    save.assert_called_once_with(result)
    assert result["total_cents"] == 100


def test_database_failure_does_not_report_cli_success(capsys):
    """A failed write produces no success JSON or private connection details."""
    with patch("sys.argv", ["ocr", "receipt.png"]):
        with patch(
            "receipts.ocr.scan_receipt",
            side_effect=ServerSelectionTimeoutError("private hostname"),
        ):
            assert main() == 1
    output = capsys.readouterr()
    assert not output.out
    assert "Could not save the scan" in output.err
    assert "private hostname" not in output.err
