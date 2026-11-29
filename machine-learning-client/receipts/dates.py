"""Identify printed purchase dates on English-language US receipts."""

from datetime import date
import re

_MONTHS = (
    (
        "January February March April May June July August September October November December"
    )
    .lower()
    .split()
)
_MONTH_NUMBER = {name[:3]: month for month, name in enumerate(_MONTHS, 1)}
_MONTH_WORD = "|".join([*_MONTHS, "sept", *_MONTH_NUMBER])
_NAMED_MONTH = rf"(?:{_MONTH_WORD})\.?"
DATE_TOKEN = re.compile(
    r"(?<![\w/-])(?:"
    r"(?P<iso>\d{4}-\d{2}-\d{2})"
    r"|(?P<us>\d{1,2}(?P<sep>[/-])\d{1,2}(?P=sep)(?:\d{4}|\d{2}))"
    rf"|(?P<month_first>{_NAMED_MONTH} \d{{1,2}},? \d{{4}})"
    rf"|(?P<day_first>\d{{1,2}} {_NAMED_MONTH} \d{{4}})"
    r")(?![\w/-])",
    re.IGNORECASE,
)

# The closest label before a date determines its role, even with two dates on one line.
_LABEL = (
    r"\b(?:(?P<other>return (?:by(?: date)?|until|date)|refund by|valid (?:until|through|thru)"
    r"|best (?:by|before)|use by|(?:expiry|expiration)(?: date)?|(?:delivery|due) date"
    r"|expires?|due by)"
    r"|(?P<sale>(?:sale|purchase|transaction) date|date (?:of (?:sale|purchase)|paid))"
    r"|date)\b"
)
_TOKENS = re.compile(rf"{DATE_TOKEN.pattern}|(?P<label>{_LABEL})", re.IGNORECASE)
_DATE_HEADING = re.compile(_LABEL + r"\s*[:#-]?", re.IGNORECASE)


def is_date_line(line: str) -> bool:
    """Recognize a date or a standalone date label when scanning merchant headings."""
    return bool(DATE_TOKEN.search(line) or _DATE_HEADING.fullmatch(line))


def _calendar_date(match: re.Match) -> str:
    if match["iso"]:
        return date.fromisoformat(match["iso"]).isoformat()
    if match["us"]:
        month, day, year = match["us"].split(match["sep"])
        if len(year) == 2:
            # Use the same fixed century boundary as Python's %y directive.
            year = ("20" if int(year) <= 68 else "19") + year
        return date(int(year), int(month), int(day)).isoformat()

    words = match.group().lower().replace(",", "").replace(".", "").split()
    if match["month_first"]:
        month, day, year = words
    else:
        day, month, year = words
    return date(int(year), _MONTH_NUMBER[month[:3]], int(day)).isoformat()


def _priority(label: re.Match | None) -> int:
    if label is None:
        return 0
    if label["other"]:
        return -1
    return 2 if label["sale"] else 1


def purchase_date(lines: list[str]) -> str | None:
    """Return the unique best-supported date or leave it for manual review."""
    candidates = {}
    carried_label = None
    for line in lines:
        label = carried_label
        carried_label = None
        for match in _TOKENS.finditer(line):
            if match["label"]:
                label = match
                # OCR may print the value on the line directly below its label.
                if not line[match.end() :].strip(" :#-"):
                    carried_label = match
                continue
            priority = _priority(label)
            if priority < 0:
                continue
            try:
                value = _calendar_date(match)
            except ValueError:
                continue
            candidates.setdefault(priority, set()).add(value)

    if not candidates:
        return None
    best = candidates[max(candidates)]
    return next(iter(best)) if len(best) == 1 else None
