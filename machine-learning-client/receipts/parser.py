"""Extract printed merchant names, dates and amounts from OCR text on US receipts."""

import re

from receipts.dates import is_date_line, purchase_date

_MONEY = r"(-?(?:\d{1,3}(?:\s*,\s*\d{3})+|\d+)\s*[.,]\s*\d{2})"
_TOTAL = re.compile(
    rf"(grand total|total(?: due| paid)?|amount due|balance due)\s*:?\s*\$?\s*{_MONEY}",
    re.IGNORECASE,
)
_TAX = re.compile(
    r"(?:total tax|sales tax|tax|VAT)\s*(?:\(?\d+(?:[.,]\d+)?\s*%\)?)?"
    rf"\s*:?\s*\$?\s*{_MONEY}",
    re.IGNORECASE,
)
_SUBTOTAL = re.compile(rf"sub\s*-?\s*total\s*:?\s*\$?\s*{_MONEY}", re.IGNORECASE)
_MERCHANT_LABEL = re.compile(r"(?:merchant|store)(?: name)?\s*:\s*(.*)", re.IGNORECASE)
_STORE_NUMBER = re.compile(
    r"#?\s*\d+(?:\s*[|;,]?\s*(?:register|reg|till|terminal|cashier)\b.*)?",
    re.IGNORECASE,
)
_ITEM_HEADER = re.compile(
    r"^(?:items?|qty|quantity|description)"
    r"(?:$|\s+(?:qty|quantity|price|amount|description|item)\b)",
    re.IGNORECASE,
)
_PRICE = re.compile(r"\b\d+[.,]\d{2}\b")
# A bare leading decimal can be part of a name such as "5.11 Tactical".
_DECIMAL_NAME_PREFIX = re.compile(r"^\d+\.\d{2}\s+(?=[^\W\d_])")
_ADDRESS_UNIT = re.compile(
    r"(?:suite|ste|apartment|apt|unit|floor|fl|room|rm|building|bldg)\.?"
    r"\s*#?\s*(?:[A-Z]|[A-Z]?\d[\w-]*)[.,]?",
    re.IGNORECASE,
)
_HEADER_NOISE = re.compile(
    r"^(?:(?:sales |payment |purchase )?receipt|(?:tax )?invoice"
    r"|(?:merchant|customer|cardholder) copy|welcome(?: to)?)\s*[!:.]*$"
    r"|^(?:sub[ -]?total|grand total|total(?: due| paid)?|sales tax|tax|vat|amount due|balance due"
    r"|cash|change)\s*(?:$|[:$(]|[-+]?\d)"
    r"|^(?:thank you\b|(?:tel|phone|fax)\b|www\.|https?://)"
    r"|^(?:date|time|cashier|register|server|table|order)\s*[:#]"
    r"|^(?:merchant|store|order|transaction|receipt|invoice)\s*(?:#|no\b|id\b|number\b|:)"
    r"|^\d+\s+.*\b(?:street|st|ave|avenue|road|rd|blvd|lane|ln|drive|dr)\b"
    r"|\b[A-Z]{2}\s+\d{5}\b|@",
    re.IGNORECASE,
)


_AMOUNT_ONLY = re.compile(rf"\$?\s*{_MONEY}")
_LEADER_DOTS = re.compile(r"(?<=[A-Za-z%):])\s*\.{2,}(?=\s*(?:\$|-?\d|$))")
_SUMMARY_PATTERNS = (_TOTAL, _TAX, _SUBTOTAL)


def _cents(amount: str) -> int:
    return int(re.sub(r"[.,\s]", "", amount))


def _unambiguous(values: set[int]) -> int | None:
    return next(iter(values)) if len(values) == 1 else None


def _summary_rows(lines: list[str]):
    """Join an isolated price to its printed label when the pairing is unambiguous."""
    for index, line in enumerate(lines):
        if not _AMOUNT_ONLY.fullmatch(line):
            yield line
            continue
        if index == 0 or not lines[index - 1]:
            continue
        if index + 1 < len(lines) and _AMOUNT_ONLY.fullmatch(lines[index + 1]):
            # A column of prices cannot reliably be matched to a column of labels.
            continue
        if index > 1 and any(
            pattern.fullmatch(f"{lines[index - 2]} {line}")
            for pattern in _SUMMARY_PATTERNS
        ):
            # Two consecutive summary labels could refer to this single amount.
            continue
        yield f"{lines[index - 1]} {line}"


def _merchant_identity(name: str) -> str:
    """Match repeated logo/header spellings without punctuation or branch IDs."""
    return "".join(char for char in name.partition("#")[0].casefold() if char.isalnum())


def _printed_merchant(lines: list[str]) -> str | None:
    """Prefer a labeled merchant over the first plausible heading above the date."""
    heading = None
    above_date = True
    for line in lines[:8]:
        line = line.strip(" *|=")
        labeled = _MERCHANT_LABEL.fullmatch(line)
        name = labeled.group(1) if labeled else line
        if labeled and _STORE_NUMBER.fullmatch(name):
            continue
        if is_date_line(line):
            above_date = False
            continue
        if not labeled:
            if _ADDRESS_UNIT.fullmatch(line):
                continue
            # A second amount or a currency-marked price still starts the items.
            prefix = _DECIMAL_NAME_PREFIX.match(line)
            if _ITEM_HEADER.match(line) or _PRICE.search(
                line, prefix.end() if prefix else 0
            ):
                break
        if not any(char.isalpha() for char in name) or _HEADER_NOISE.search(
            _LEADER_DOTS.sub(" ", name).strip()
        ):
            continue
        if labeled:
            return name
        if above_date and (
            heading is None
            or (
                len(name) > len(heading)
                and _merchant_identity(name) == _merchant_identity(heading)
            )
        ):
            heading = name
    return heading


def parse_receipt(text: str) -> dict[str, str | int | None]:
    """Return the printed merchant, date, and amounts in integer cents for review."""
    # Preserve gaps and page boundaries when pairing prices with preceding labels.
    layout = [
        " ".join(line.split()) for line in text.replace("\f", "\n\n").splitlines()
    ]
    lines = [line for line in layout if line]
    paid_totals = set()
    totals = set()
    balances = set()
    taxes = set()
    subtotals = set()
    summary = [_LEADER_DOTS.sub(" ", line).strip() for line in layout]
    for line in _summary_rows(summary):
        total = _TOTAL.fullmatch(line)
        if total:
            label = total.group(1).lower()
            cents = _cents(total.group(2))
            if label == "total paid":
                paid_totals.add(cents)
            elif label in {"amount due", "balance due"}:
                balances.add(cents)
            else:
                totals.add(cents)
        tax = _TAX.fullmatch(line)
        if tax:
            taxes.add(_cents(tax.group(1)))
        subtotal = _SUBTOTAL.fullmatch(line)
        if subtotal:
            subtotals.add(_cents(subtotal.group(1)))

    return {
        "merchant": _printed_merchant(lines),
        "date": purchase_date(lines),
        "subtotal_cents": _unambiguous(subtotals),
        "total_cents": _unambiguous(paid_totals or totals or balances),
        "tax_cents": _unambiguous(taxes),
    }
