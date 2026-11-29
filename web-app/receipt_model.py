"""Validate reviewed receipt documents before they reach MongoDB."""

from datetime import date

CATEGORIES = {"food", "transport", "shopping", "other"}
FIELDS = {
    "merchant",
    "date",
    "subtotal_cents",
    "tax_cents",
    "total_cents",
    "category",
    "raw_text",
}


def valid_date(value):
    """Require a real date in the frontend's YYYY-MM-DD format."""
    if not isinstance(value, str):
        raise ValueError("date must use YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError("date must use YYYY-MM-DD") from error
    if parsed.isoformat() != value:
        raise ValueError("date must use YYYY-MM-DD")
    return value


def validate_receipt(data, partial=False):
    """Return only normalized, allowed fields; reject invalid JSON values."""
    if not isinstance(data, dict) or not data:
        raise ValueError("Send a nonempty JSON object")
    if set(data) - FIELDS:
        raise ValueError("Unknown or read-only receipt field")
    if not partial and not {"merchant", "date", "total_cents"}.issubset(data):
        raise ValueError("merchant, date and total_cents are required")
    result = dict(data)
    if "merchant" in result:
        merchant = result["merchant"]
        if not isinstance(merchant, str) or not 1 <= len(merchant.strip()) <= 200:
            raise ValueError("merchant must contain 1 to 200 characters")
        result["merchant"] = merchant.strip()
    if "date" in result:
        valid_date(result["date"])
    validate_amounts(result)
    if "category" in result:
        category = "other" if result["category"] == "" else result["category"]
        if not isinstance(category, str) or category not in CATEGORIES:
            raise ValueError("category must be food, transport, shopping or other")
        result["category"] = category
    if "raw_text" in result:
        value = result["raw_text"]
        if value is not None and (not isinstance(value, str) or len(value) > 20000):
            raise ValueError("raw_text must be null or a string up to 20000 characters")
    if not partial:
        for field, value in {
            "subtotal_cents": None,
            "tax_cents": None,
            "category": "other",
            "raw_text": None,
        }.items():
            result.setdefault(field, value)
    return result


def validate_amounts(result):
    """Reject fractional, boolean, negative and out-of-range cent values."""
    for field in ("subtotal_cents", "tax_cents", "total_cents"):
        if field not in result:
            continue
        value = result[field]
        if value is None and field != "total_cents":
            continue
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or not 0 <= value <= 2**63 - 1
        ):
            raise ValueError(f"{field} must be a nonnegative integer in cents")
