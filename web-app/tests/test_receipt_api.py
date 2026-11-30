"""Verify reviewed receipt routes at the Flask and database boundary."""

from unittest.mock import MagicMock

from bson import ObjectId
import pytest
from pymongo.errors import DuplicateKeyError, ServerSelectionTimeoutError

from tests.helpers import signed_in_client

from app import create_app

RECEIPT = {"merchant": "Corner Deli", "date": "2026-11-25", "total_cents": 1875}
URL = "/api/receipts"


@pytest.fixture(name="receipt_api")
def receipt_api_fixture():
    """Supply an isolated collection and a Flask client."""
    collection = MagicMock()
    return (
        signed_in_client(create_app({"TESTING": True}, collection=collection)),
        collection,
    )


def test_create_and_retrieve(receipt_api):
    """Create a normalized record with a retrievable ID and Location."""
    client, collection = receipt_api
    identifier = ObjectId()
    collection.insert_one.return_value.inserted_id = identifier
    response = client.post(URL, json=RECEIPT)
    assert response.status_code == 201
    document = collection.insert_one.call_args.args[0]
    assert document["subtotal_cents"] is None
    assert document["category"] == "other"
    assert document["total_cents"] == 1875
    assert response.json["id"] == str(identifier)
    assert response.json["created_at"].endswith("Z")
    assert response.headers["Location"] == f"{URL}/{identifier}"
    collection.find_one.return_value = document
    fetched = client.get(response.headers["Location"])
    assert fetched.status_code == 200
    assert fetched.json == response.json
    collection.find_one.assert_called_once_with(
        {"_id": identifier, "owner_id": "tester"}
    )


def test_list_filters(receipt_api):
    """Filter by date and category, sort newest first and paginate the list."""
    client, collection = receipt_api
    identifier = ObjectId()
    cursor = collection.find.return_value
    cursor.sort.return_value.skip.return_value.limit.return_value = [
        {**RECEIPT, "_id": identifier, "category": "food"}
    ]
    response = client.get(
        URL
        + "?category=food&start_date=2026-11-01&end_date=2026-11-30&limit=2&offset=1"
    )
    assert response.status_code == 200
    assert response.json["receipts"][0]["id"] == str(identifier)
    assert response.json["limit"] == 2
    assert response.json["offset"] == 1
    collection.find.assert_called_once_with(
        {
            "owner_id": "tester",
            "category": "food",
            "date": {"$gte": "2026-11-01", "$lte": "2026-11-30"},
        }
    )
    cursor.sort.assert_called_once_with([("date", -1), ("_id", -1)])
    cursor.sort.return_value.skip.assert_called_once_with(1)
    cursor.sort.return_value.skip.return_value.limit.assert_called_once_with(2)


@pytest.mark.parametrize(
    "query",
    [
        "category=unknown",
        "start_date=2026-11-30&end_date=2026-11-01",
        "limit=x",
        "limit=501",
        "offset=-1",
        "limit=1&limit=2",
        "unexpected=1",
    ],
)
def test_invalid_filters(receipt_api, query):
    """Reject invalid filters before accessing the database."""
    client, collection = receipt_api
    assert client.get(f"{URL}?{query}").status_code == 400
    collection.find.assert_not_called()


def test_invalid_and_missing_ids(receipt_api):
    """Distinguish malformed IDs from a valid ID without a record."""
    client, collection = receipt_api
    assert client.get(f"{URL}/bad-id").status_code == 400
    collection.find_one.assert_not_called()
    collection.find_one.return_value = None
    assert client.get(f"{URL}/{ObjectId()}").status_code == 404


def test_invalid_save_payloads(receipt_api):
    """Reject invalid, oversized, and non-JSON bodies before inserting."""
    client, collection = receipt_api
    assert client.post(URL, json={**RECEIPT, "total_cents": True}).status_code == 400
    assert (
        client.post(URL, data="{", content_type="application/json").status_code == 400
    )
    assert client.post(URL, data="plain text").status_code == 415
    oversized = client.post(URL, json={**RECEIPT, "raw_text": "x" * 70_000})
    assert oversized.status_code == 413
    assert oversized.json == {"error": "Receipt JSON exceeds 64 KiB."}
    collection.insert_one.assert_not_called()


def test_database_error(receipt_api):
    """Report temporary database failures without exposing connection details."""
    client, collection = receipt_api
    collection.find.side_effect = ServerSelectionTimeoutError("private hostname")
    response = client.get(URL)
    assert response.status_code == 503
    assert response.json == {"error": "Database unavailable. Please try again."}


def test_patch_updates_only_supplied_fields(receipt_api):
    """Return the updated receipt and preserve its other fields."""
    client, collection = receipt_api
    identifier = ObjectId()
    old = {**RECEIPT, "_id": identifier, "created_at": "2026-11-25T00:00:00Z"}

    def update(_selector, changes, **_options):
        return {**old, **changes["$set"]}

    collection.find_one_and_update.side_effect = update
    response = client.patch(f"{URL}/{identifier}", json={"merchant": "  Updated  "})
    assert response.status_code == 200
    selector, changes = collection.find_one_and_update.call_args.args
    assert selector == {"_id": identifier, "owner_id": "tester"}
    assert set(changes["$set"]) == {"merchant", "updated_at"}
    assert response.json["merchant"] == "Updated"
    assert response.json["total_cents"] == 1875
    assert response.json["created_at"] == old["created_at"]
    assert response.json["updated_at"].endswith("Z")


@pytest.mark.parametrize("payload", [{}, {"id": "override"}, {"total_cents": -1}])
def test_patch_rejects_invalid_fields(receipt_api, payload):
    """Reject empty updates, read-only fields, and invalid amounts."""
    client, collection = receipt_api
    assert client.patch(f"{URL}/{ObjectId()}", json=payload).status_code == 400
    collection.find_one_and_update.assert_not_called()


def test_patch_enforces_json_limit(receipt_api):
    """Reject oversized updates before accessing the database."""
    client, collection = receipt_api
    response = client.patch(f"{URL}/{ObjectId()}", json={"raw_text": "x" * 70_000})
    assert response.status_code == 413
    assert response.json == {"error": "Receipt JSON exceeds 64 KiB."}
    collection.find_one_and_update.assert_not_called()


def test_patch_and_delete_missing_receipt(receipt_api):
    """Missing IDs report 404 and malformed IDs report 400."""
    client, collection = receipt_api
    collection.find_one_and_update.return_value = None
    collection.delete_one.return_value.deleted_count = 0
    assert client.patch(f"{URL}/invalid", json={"category": "food"}).status_code == 400
    assert client.delete(f"{URL}/invalid").status_code == 400
    collection.find_one_and_update.assert_not_called()
    collection.delete_one.assert_not_called()
    location = f"{URL}/{ObjectId()}"
    assert client.patch(location, json={"category": "food"}).status_code == 404
    assert client.delete(location).status_code == 404


def test_delete_receipt(receipt_api):
    """Delete the selected receipt and return an empty 204 response."""
    client, collection = receipt_api
    identifier = ObjectId()
    collection.delete_one.return_value.deleted_count = 1
    response = client.delete(f"{URL}/{identifier}")
    assert response.status_code == 204
    assert response.data == b""
    collection.delete_one.assert_called_once_with(
        {"_id": identifier, "owner_id": "tester"}
    )


@pytest.mark.parametrize("lost_response", [False, True])
def test_save_retry_returns_original_receipt(receipt_api, lost_response):
    """A retry returns one stored receipt even if the first result was lost."""
    client, store = receipt_api
    documents = []

    def insert(document):
        if documents:
            raise DuplicateKeyError("duplicate save key")
        document["_id"] = ObjectId()
        documents.append(document.copy())
        if lost_response:
            raise ServerSelectionTimeoutError("write result was lost")
        return MagicMock(inserted_id=document["_id"])

    store.insert_one.side_effect = insert
    store.find_one.side_effect = lambda _query: documents[0]
    headers = {"Idempotency-Key": "3c4f707a-0c65-4cf2-8376-f002a7f429fe"}
    first = client.post(URL, json=RECEIPT, headers=headers)
    assert first.status_code == (503 if lost_response else 201)
    retry = client.post(URL, json=RECEIPT, headers=headers)
    assert retry.status_code == 200
    assert retry.json["id"] == str(documents[0]["_id"])
    assert retry.headers["Location"] == f"{URL}/{retry.json['id']}"
    assert "_save_key" not in retry.json
    assert len(documents) == 1
    if not lost_response:
        assert first.json == retry.json
    conflict = client.post(URL, json={**RECEIPT, "total_cents": 1}, headers=headers)
    assert conflict.status_code == 409
    assert documents[0]["total_cents"] == RECEIPT["total_cents"]
    store.create_index.assert_called_with("_save_key", unique=True, sparse=True)


def test_save_rejects_invalid_retry_key(receipt_api):
    """Invalid keys are rejected before any database operation."""
    client, store = receipt_api
    response = client.post(URL, json=RECEIPT, headers={"Idempotency-Key": "invalid"})
    assert response.status_code == 400
    store.create_index.assert_not_called()
    store.insert_one.assert_not_called()
