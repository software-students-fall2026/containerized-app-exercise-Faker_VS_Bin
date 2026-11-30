The receipt parser takes OCR text from a US receipt and returns a draft for review.
parse_receipt(text) returns merchant, date (YYYY-MM-DD), subtotal_cents,
tax_cents, and total_cents. Subtotal is read from a printed subtotal line.
For the merchant, the parser checks the first eight nonempty header lines,
preferring a Merchant: or Store: label over a plausible name above the date.
Missing fields and conflicting amounts are returned as None. An explicit zero is kept.

Purchase dates can be ISO dates, US month/day/year dates with slashes or
hyphens, or English dates such as "Nov. 25, 2026" and "25 November 2026".
Numeric dates are month-first. Two-digit years 00-68 map to 2000-2068 and
69-99 to 1969-1999. Invalid dates and dates without a year are skipped.
Sale, purchase and transaction date labels take priority over a generic Date
label or an unlabeled date. Return deadlines and expiration dates are skipped.
If two dates of the same highest priority disagree, date is null for review.

Scan one English-language receipt from a PNG or JPEG with Python 3.10+.
Install the runtime dependencies with pipenv sync and run the command below
inside pipenv shell. Phone JPEGs with EXIF orientation are rotated or mirrored
to their displayed orientation before scanning. The original photo is preserved.
Install Tesseract 5 with English language data and put tesseract on PATH.
On macOS use brew install tesseract. On Ubuntu or Debian install the packages
tesseract-ocr and tesseract-ocr-eng. Run these commands from this directory:

    python -m receipts.ocr tests/fixtures/corner-deli.png

The command prints JSON with raw_text and the parsed fields. On the synthetic
CORNER DELI receipt, it reads a subtotal of 1722 cents, tax of 153 cents, and
a total of 1875 cents. Replace its path with your own receipt, quoted if needed.

A printed subtotal, tax or total can share a line with its amount or have the
amount alone on the next line. For example, "Sales tax (8.875%)" followed by
"$1.53" gives tax_cents=153. Dotted leaders between labels and prices are
accepted. Blank lines, page breaks and separate columns of labels or prices
leave the pairing uncertain, so those split amounts are left for manual review.

On restaurant receipts, "Total Paid" takes priority over "Total" and "Balance Due".
For example, a receipt with a total of $18.75 and a printed payment of $21.75
gives total_cents=2175. Suggested tips leave the total unchanged.
Conflicting "Total Paid" amounts leave total_cents empty for review.

For local tests, install Python 3.10 and Pipenv, then run from this directory:

    pipenv sync --dev
    pipenv run python -m pytest
    pipenv run black --check receipts tests
    pipenv run pylint receipts tests

pytest runs the existing unittest tests, including the real sample scan.
Tesseract with English language data must be installed for the image tests.
Coverage of the receipts package must be at least 80% or the test command fails.

After editing Pipfile, regenerate and commit Pipfile.lock with Python 3.10:
    pipenv lock

For Docker build, sample scan, custom-image mounts, and containerized test
commands, see ../README.md. The Docker test target uses Pipenv 2024.4.1.

OCR HTTP service

From this directory, start the service with Python and Tesseract installed:

    python -m receipts.api

Or start it from the existing receipt-ocr Docker image:

    docker run --rm -p 127.0.0.1:8001:8001 --entrypoint python receipt-ocr -m receipts.api --host 0.0.0.0

POST a single image as the raw request body with Content-Length and the matching
Content-Type (image/png or image/jpeg). The upload limit is 5,000,000 bytes.

    curl -H 'Content-Type: image/png' --data-binary @tests/fixtures/corner-deli.png http://127.0.0.1:8001/ocr

Success returns HTTP 200 and the same JSON fields as the CLI. Unknown fields
are null and money is in cents. The service discards the upload after scanning.
Errors return a JSON object with an error string. A 413 means the file is too
large, 415 means unsupported media, and 422 means the image could not be read.
Engine unavailability returns 503 and an OCR timeout returns 504.
