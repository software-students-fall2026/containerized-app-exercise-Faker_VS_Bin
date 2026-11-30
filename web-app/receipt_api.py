"""JSON receipt endpoints backed by a MongoDB collection."""

from datetime import datetime, timezone
from uuid import UUID
from bson import ObjectId
from flask import Blueprint, current_app, jsonify, request, url_for
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge, UnsupportedMediaType
from receipt_model import CATEGORIES, valid_date, validate_receipt
from auth import owner_filter

api = Blueprint("receipts", __name__, url_prefix="/api/receipts")


@api.errorhandler(ValueError)
def invalid_receipt(error):
    """Return validation failures in the API's JSON format."""
    return jsonify(error=str(error)), 400


@api.errorhandler(BadRequest)
@api.errorhandler(UnsupportedMediaType)
def invalid_json(error):
    """Return useful errors when the request cannot be decoded as JSON."""
    message = "Send an application/json body." if error.code == 415 else "Invalid JSON."
    return jsonify(error=message), error.code


@api.errorhandler(RequestEntityTooLarge)
def oversized_receipt(_error):
    """Keep the JSON limit independent of the OCR image limit."""
    return jsonify(error="Receipt JSON exceeds 64 KiB."), 413


@api.errorhandler(PyMongoError)
def unavailable_database(error):
    """Report a database failure without exposing the connection details."""
    current_app.logger.warning(
        "Receipt database request failed (%s)", type(error).__name__
    )
    return jsonify(error="Database unavailable. Please try again."), 503


def collection():
    """Return the application's receipt collection."""
    return current_app.extensions["receipts"]


def timestamp():
    """Return a UTC timestamp safe for JSON and consistent across clients."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def serialize(document):
    """Expose a string id without mutating the stored MongoDB document."""
    return {
        "id": str(document["_id"]),
        **{
            key: value
            for key, value in document.items()
            if key not in {"_id", "_save_key", "owner_id"}
        },
    }


def object_id(value):
    """Reject malformed IDs before querying MongoDB."""
    if not ObjectId.is_valid(value):
        raise ValueError("Invalid receipt id")
    return ObjectId(value)


@api.post("")
def save_receipt():
    """Save reviewed data, returning the same receipt for a retried operation."""
    request.max_content_length = 65_536
    fields = validate_receipt(request.get_json())
    document = fields.copy()
    document.update(owner_filter())
    key = request.headers.get("Idempotency-Key")
    if key is not None:
        key = f"{document['owner_id']}:{UUID(key)}"
        # The unique index also protects simultaneous retries on different workers.
        collection().create_index("_save_key", unique=True, sparse=True)
        document["_save_key"] = key
    document["created_at"] = document["updated_at"] = timestamp()
    status = 201
    try:
        result = collection().insert_one(document)
        document["_id"] = result.inserted_id
    except DuplicateKeyError:
        if key is None:
            raise
        existing = collection().find_one({"_save_key": key, **owner_filter()})
        if existing is None:
            raise
        if any(existing.get(field) != value for field, value in fields.items()):
            return (
                jsonify(error="This save key was already used for other details."),
                409,
            )
        document = existing
        status = 200
    response = jsonify(serialize(document))
    response.status_code = status
    response.headers["Location"] = url_for(
        "receipts.get_receipt", receipt_id=str(document["_id"])
    )
    return response


@api.get("")
def list_receipts():
    """List recent expenses, optionally restricted to a category/date range."""
    allowed = {"category", "start_date", "end_date", "limit", "offset"}
    if set(request.args) - allowed or any(
        len(values) != 1 for _, values in request.args.lists()
    ):
        raise ValueError("Unknown or repeated query parameter")
    try:
        limit = int(request.args.get("limit", "100"))
        offset = int(request.args.get("offset", "0"))
    except ValueError as error:
        raise ValueError("limit and offset must be integers") from error
    if not 1 <= limit <= 500 or not 0 <= offset <= 2**31 - 1:
        raise ValueError("limit must be 1 to 500; offset must be 0 to 2147483647")
    query = owner_filter()
    category = request.args.get("category")
    if category is not None:
        if category not in CATEGORIES:
            raise ValueError("Invalid category")
        query["category"] = category
    start = request.args.get("start_date")
    end = request.args.get("end_date")
    bounds = {}
    if start is not None:
        bounds["$gte"] = valid_date(start)
    if end is not None:
        bounds["$lte"] = valid_date(end)
    if start is not None and end is not None and start > end:
        raise ValueError("start_date must not follow end_date")
    if bounds:
        query["date"] = bounds
    documents = (
        collection()
        .find(query)
        .sort([("date", -1), ("_id", -1)])
        .skip(offset)
        .limit(limit)
    )
    return jsonify(
        receipts=[serialize(doc) for doc in documents], limit=limit, offset=offset
    )


@api.get("/<receipt_id>")
def get_receipt(receipt_id):
    """Retrieve one stored receipt."""
    document = collection().find_one({"_id": object_id(receipt_id), **owner_filter()})
    if document is None:
        return jsonify(error="Receipt not found"), 404
    return jsonify(serialize(document))


@api.patch("/<receipt_id>")
def edit_receipt(receipt_id):
    """Atomically update only the supplied editable fields."""
    identifier = object_id(receipt_id)
    request.max_content_length = 65_536
    changes = validate_receipt(request.get_json(), partial=True)
    changes["updated_at"] = timestamp()
    document = collection().find_one_and_update(
        {"_id": identifier, **owner_filter()},
        {"$set": changes},
        return_document=ReturnDocument.AFTER,
    )
    if document is None:
        return jsonify(error="Receipt not found"), 404
    return jsonify(serialize(document))


@api.delete("/<receipt_id>")
def delete_receipt(receipt_id):
    """Delete one receipt and its expense record."""
    result = collection().delete_one({"_id": object_id(receipt_id), **owner_filter()})
    if result.deleted_count == 0:
        return jsonify(error="Receipt not found"), 404
    return "", 204
