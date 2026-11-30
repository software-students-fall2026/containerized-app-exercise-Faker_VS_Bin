"""Persist OCR analysis separately from reviewed expense records."""

from datetime import datetime, timezone
import os

from pymongo import MongoClient


def save_scan(result):
    """Store a scan when MongoDB is configured; standalone OCR remains usable."""
    uri = os.environ.get("MONGO_URI")
    if not uri:
        return
    with MongoClient(
        uri,
        serverSelectionTimeoutMS=3000,
        connectTimeoutMS=3000,
        socketTimeoutMS=5000,
    ) as client:
        database = client[os.environ.get("MONGO_DB", "receipt_tracker")]
        database["ocr_scans"].insert_one(
            {**result, "scanned_at": datetime.now(timezone.utc)}
        )
