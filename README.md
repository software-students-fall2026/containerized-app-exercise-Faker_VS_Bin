[![ML client CI](https://github.com/software-students-fall2026/containerized-app-exercise-Faker_VS_Bin/actions/workflows/ml-client-ci.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/containerized-app-exercise-Faker_VS_Bin/actions/workflows/ml-client-ci.yml)
[![Web app CI](https://github.com/software-students-fall2026/containerized-app-exercise-Faker_VS_Bin/actions/workflows/web-app-ci.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/containerized-app-exercise-Faker_VS_Bin/actions/workflows/web-app-ci.yml)
[![Lint-free](https://github.com/software-students-fall2026/containerized-app-exercise-Faker_VS_Bin/actions/workflows/lint.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/containerized-app-exercise-Faker_VS_Bin/actions/workflows/lint.yml)

# Receipt Scanner & Expense Tracker

This project scans receipts, lets users review the extracted information, and
tracks spending. The OCR client uses Tesseract to read English-language PNG and
JPEG receipts. It returns recognized text and fields such as the purchase date,
total, and tax. Amounts are stored in integer cents. Missing or conflicting OCR
fields are returned as `null`.

Docker Compose runs the web app, OCR service, and MongoDB together. The upload
page scans receipts and lets users review the extracted details. The receipt
API saves and retrieves reviewed receipts in MongoDB. The expense dashboard
shows monthly spending totals and a breakdown by category.
See the [assignment requirements](./instructions.md).

## Team

- [Yuyang](https://github.com/Yuyang-Ding1102) — Docker and infrastructure
- [Ali](https://github.com/AliG119) — Frontend and receipt upload
- [Yvonne](https://github.com/Lyvoj) — Dashboard and analytics
- [Sirius](https://github.com/S1rius-Yang) — Backend APIs and database
- [Zihan](https://github.com/Vent1Zzz) — OCR and receipt processing

## Run the receipt scanner with Docker Compose

With Docker running, execute from the repository root:

```sh
docker compose up -d --build --wait
docker compose ps
```

Open [http://localhost:8000/](http://localhost:8000/), create an account or log in,
choose a PNG/JPEG receipt, then click **Scan receipt**. Review the fields and
click **Save expense**.
The bundled `machine-learning-client/tests/fixtures/corner-deli.png` is a sample.

If port 8000 is occupied, set `WEB_PORT` before startup: `export WEB_PORT=8002`
on macOS/Linux, or `$env:WEB_PORT="8002"` in PowerShell. Open that port instead.

The web app calls `http://ocr:8001/ocr` through `OCR_URL` and connects to
`mongodb://mongodb:27017` through `MONGO_URI`. Both connections run on the
Compose network. Stop the stack with `docker compose down`.

OCR also connects through `MONGO_URI` and stores recognized text, extracted
fields, and a UTC scan timestamp in `receipt_tracker.ocr_scans`. These scans
are separate from reviewed expenses in `receipts` and do not affect dashboard
totals. Both services use `receipt_tracker` unless `MONGO_DB` is configured.
If a configured database cannot save a scan, OCR reports an error.

## Accounts and private ledgers

Create an account at `/register` or sign in at `/login`. Usernames are
case-insensitive and use 3–32 letters, numbers, or underscores. Passwords use
8–128 characters and are stored as hashes in MongoDB's `users` collection.
Use **Log out** to end your session.

Each account sees only its own receipts, dashboard, and CSV export. Existing
receipts without an owner remain in MongoDB and are not assigned to new users.
Accounts and receipts survive container recreation through the existing volume.

Optionally set a long, random `SECRET_KEY` environment variable before starting
Compose to preserve login sessions across Web restarts. Without it, a random
key is generated at startup and users sign in again after a Web restart.
Sessions expire after seven days of inactivity. For HTTPS hosting, set
`SESSION_COOKIE_SECURE=true`; leave it false for local HTTP development.

Private API calls require the login session cookie. Requests that change data
also require `X-CSRF-Token` from the current page; the upload interface sends it
automatically. Anonymous API calls return `401`, invalid CSRF tokens return
`403`, and another account's receipt IDs return `404`.

## Run MongoDB with Docker Compose

With Docker running, execute from the repository root:

```sh
docker compose up -d --wait mongodb
docker compose ps
```

The service uses `mongo:7.0.48` and publishes its port only on localhost.
Connect from your computer with `mongodb://127.0.0.1:27017/receipt_tracker`.
This local development service requires no credentials or starter data.

If port 27017 is occupied, set `MONGO_PORT` before starting the service:
`export MONGO_PORT=27018` on macOS/Linux, or `$env:MONGO_PORT="27018"` in
PowerShell. Use that port in your connection URI as well.

Open a database shell inside the container:

```sh
docker compose exec mongodb mongosh receipt_tracker
```

Stop with `docker compose down`. Data is stored in the named `mongo_data` volume
and survives container removal and recreation. Adding `--volumes` to `down`
deletes the stored data.

## Run the Web page with Docker

Install Docker with a running Linux container engine (Docker Desktop on macOS
or Windows, or Docker Engine on Linux). From the repository root, build and run:

```sh
docker build -t receipt-web ./web-app
docker run --rm -p 127.0.0.1:8000:5000 receipt-web
```

Open [http://localhost:8000/](http://localhost:8000/) in your browser. Python and
the locked dependencies are installed inside the image. No local Python setup
is needed. The image includes the Flask app, HTML template, and static JavaScript
and runs as a non-root user with debug mode disabled.

This command previews the login and registration pages. Use the Compose setup
above for account storage, receipt scanning, and the dashboard.

The container uses Flask's development server for this local preview. Port 8000
on your computer maps to port 5000 inside the container. If port 8000 is in use,
run `docker run --rm -p 127.0.0.1:8001:5000 receipt-web` and open
[http://localhost:8001/](http://localhost:8001/).

Press `Ctrl+C` in the terminal to stop the server. The `--rm` option removes the
stopped container. After changing the app, template, or JavaScript, rebuild the
image and start a new container to see the changes.

## Test the Web app

Run from the repository root:

```sh
docker build --target test -t receipt-web-test ./web-app
docker run --rm receipt-web-test
```

The pytest and pytest-flask tests cover login, registration, account isolation,
the upload page, OCR requests, database configuration, receipt validation,
the receipt API, and dashboard summaries.
Python server coverage must reach 80%.

## Reviewed receipt data

The backend validates reviewed receipt objects with these field names. For example:

```json
{
  "merchant": "Corner Deli",
  "date": "2026-11-25",
  "subtotal_cents": null,
  "tax_cents": null,
  "total_cents": 1875,
  "category": "food",
  "raw_text": null
}
```

- Required fields: `merchant` (a nonblank string, up to 200 characters after
  trimming), `date` (a valid `YYYY-MM-DD` calendar date), and `total_cents`.
- Amounts use nonnegative integer cents. For example, `1875` means $18.75.
  Fractional values, booleans, and values above the signed 64-bit integer limit
  are rejected.
- `subtotal_cents` and `tax_cents` may be omitted or `null` when unknown.
  `total_cents` must be provided and cannot be `null`.
- `category` must be `food`, `transport`, `shopping`, or `other`. Omitting it or
  sending an empty string defaults to `other`. The API rejects `null` for this
  field.
- `raw_text` may be omitted, `null`, or a string up to 20,000 characters.
  Unknown fields are rejected.

The frontend should convert dollar inputs to integer cents before submission.
Use `POST /api/receipts` to save a reviewed receipt, `GET /api/receipts` to list
saved receipts, and `GET /api/receipts/<id>` to retrieve a single receipt.

### Update or delete a saved receipt

Start the services with Docker Compose, then copy the `id` from the response
when you create a receipt or from an entry returned by `GET /api/receipts`.
Use a test receipt for this example. Set `WEB_URL` to match your `WEB_PORT`.
For local API testing, set `SESSION_COOKIE` to your browser's `session=...`
cookie and `CSRF_TOKEN` to the current page's hidden `csrf_token` value. Keep
these values private; the browser interface manages them automatically.

```sh
WEB_URL=http://localhost:8000
RECEIPT_ID=replace-with-your-test-receipt-id

curl -fsS -i -X PATCH "$WEB_URL/api/receipts/$RECEIPT_ID" \
  -b "$SESSION_COOKIE" -H "X-CSRF-Token: $CSRF_TOKEN" \
  -H 'Content-Type: application/json' \
  --data '{"total_cents":2050}'

curl -fsS -i -X DELETE "$WEB_URL/api/receipts/$RECEIPT_ID" \
  -b "$SESSION_COOKIE" -H "X-CSRF-Token: $CSRF_TOKEN"
```

`PATCH` applies the supplied fields and returns the updated receipt with
`200 OK`. Refresh the dashboard after updating the receipt to see the new
total. `DELETE` removes the saved expense and returns `204 No Content`.
Both endpoints return `400 Bad Request` for a malformed ID or
`404 Not Found` if the ID is valid but the receipt does not exist.

## Demo the expense dashboard

Start Compose and create a new account. Upload the bundled sample image,
scan it, and review the fields before saving. Remove the image and upload it
again to create the second example with these edited values:

| Merchant | Date | Total | Category |
| --- | --- | --- | --- |
| Demo Cafe | 2026-11-25 | $18.75 | Food |
| Demo Transit | 2026-12-01 | $7.25 | Transport |

Open **Dashboard** after saving both receipts.

If you started with an empty account, the monthly table should show $18.75 for
November 2026 and $7.25 for December 2026. The category chart should show Food
at $18.75 and Transport at $7.25. Saving these examples again adds two more
receipts to that account's totals. A second account starts with an empty ledger.

## Run OCR with Docker

Install Docker with a running Linux container engine (Docker Desktop on macOS
or Windows, or Docker Engine on Linux). Run these commands from the repository
root. Python and Tesseract are installed inside the image.

```sh
docker build -t receipt-ocr ./machine-learning-client
docker run --rm receipt-ocr samples/corner-deli.png
```

The bundled synthetic receipt produces a result with these fields, plus
`raw_text` containing the recognized receipt text:

```json
{
  "date": "2026-11-25",
  "total_cents": 1875,
  "tax_cents": 153
}
```

To scan your own image, mount a directory containing receipts as read-only.
For example, create a `receipts` directory at the repository root and put
`my-receipt.jpg` in it.

macOS/Linux shell:

```sh
docker run --rm \
  --mount "type=bind,source=$(pwd)/receipts,target=/data,readonly" \
  receipt-ocr /data/my-receipt.jpg
```

Windows PowerShell:

```powershell
docker run --rm --mount "type=bind,source=$((Get-Location).Path)/receipts,target=/data,readonly" receipt-ocr /data/my-receipt.jpg
```

The mounted files must be readable by the container's non-root user. Run
`docker run --rm receipt-ocr --help` for usage. Invalid or unreadable images
produce an error on stderr and a nonzero exit code. Successful scans print JSON
to stdout. The client processes one image and exits.

Standalone OCR prints JSON without storing data when `MONGO_URI` is unset.
To run the CLI with storage using the Compose database:

```sh
docker compose run --rm --entrypoint python ocr -m receipts.ocr samples/corner-deli.png
```

## Test the OCR client

Build the test target and run the existing tests, including recognition of the
real sample image with Tesseract:

```sh
docker build --target test -t receipt-ocr-test ./machine-learning-client
docker run --rm receipt-ocr-test
```

The test command uses pytest and fails if coverage of the `receipts` package is
below 80%. Test dependencies are installed from `Pipfile.lock`. The final runtime
image contains the OCR code and Tesseract without the test tools.

To run the formatting and lint checks in the same test image:

```sh
docker run --rm receipt-ocr-test black --check receipts tests
docker run --rm receipt-ocr-test pylint receipts tests
```

For development without Docker, see the
[client setup instructions](./machine-learning-client/readme.txt).

## Continuous integration

`ML client CI` runs for pull requests targeting `main`/`master`, pushes to those
branches, and manual dispatches. It builds the test image, runs pytest with the
80% coverage threshold, builds the runtime image, and checks both a successful
sample scan and rejection of an invalid image. It does not publish images.

`Web app CI` runs for pull requests targeting `main`/`master` and pushes to those
branches. It builds the Web test image, runs pytest with the existing 80% server
coverage requirement, and builds the Web runtime image.

The separate `lint-free` workflow checks Black and Pylint for each subsystem
that contains Python files.
