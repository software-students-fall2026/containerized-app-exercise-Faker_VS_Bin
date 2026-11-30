"""Receipt upload, OCR forwarding, and expense dashboard."""

import csv
import os
from datetime import timedelta
from io import StringIO
from secrets import token_hex

import requests
from flask import Flask, Response, jsonify, render_template, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from receipt_api import api
from receipt_model import CATEGORIES, valid_date
from auth import auth, owner_filter


def format_dollars(total_cents):
    """Format an integer-cent amount for display."""
    dollars, cents = divmod(total_cents, 100)
    return f"{dollars}.{cents:02d}"


def spending_summary_rows(receipts, selected_month=""):
    """Build monthly and category totals from saved receipts."""
    monthly_totals = {}
    category_totals = {}

    for receipt in receipts:
        amount = receipt.get("total_cents")
        if not isinstance(amount, int) or isinstance(amount, bool) or amount < 0:
            continue

        try:
            receipt_date = valid_date(receipt.get("date"))
        except ValueError:
            continue

        month = receipt_date[:7]
        monthly_totals[month] = monthly_totals.get(month, 0) + amount

        if selected_month and month != selected_month:
            continue

        category = receipt.get("category")
        if not isinstance(category, str) or category not in CATEGORIES:
            category = "other"
        category_totals[category] = category_totals.get(category, 0) + amount

    monthly_rows = [
        {"month": month, "amount": format_dollars(amount), "total_cents": amount}
        for month, amount in sorted(monthly_totals.items())
    ]
    category_rows = [
        {
            "label": category.title(),
            "amount": format_dollars(amount),
            "total_cents": amount,
        }
        for category, amount in sorted(
            category_totals.items(), key=lambda entry: (-entry[1], entry[0])
        )
    ]

    return monthly_rows, category_rows


def create_app(config=None, collection=None, users=None):
    """Build an app and configure its receipt collection."""
    application = Flask(__name__)
    application.config.from_mapping(
        MONGO_URI=os.environ.get("MONGO_URI", "mongodb://localhost:27017"),
        MONGO_DB=os.environ.get("MONGO_DB", "receipt_tracker"),
        MAX_CONTENT_LENGTH=5_000_000,
        OCR_URL=os.environ.get("OCR_URL", "http://127.0.0.1:8001/ocr"),
        SECRET_KEY=os.environ.get("SECRET_KEY") or token_hex(32),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "true",
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
    )
    application.config.update(config or {})
    if collection is None or users is None:
        mongo = MongoClient(
            application.config["MONGO_URI"],
            serverSelectionTimeoutMS=3000,
            connectTimeoutMS=3000,
            socketTimeoutMS=5000,
            connect=False,
        )
        application.extensions["mongo_client"] = mongo
        database = mongo[application.config["MONGO_DB"]]
        if collection is None:
            collection = database["receipts"]
        if users is None:
            users = database["users"]
    application.extensions["receipts"] = collection
    application.extensions["users"] = users
    application.register_blueprint(api)
    application.register_blueprint(auth)

    @application.get("/")
    def upload_receipt():
        """Render the existing receipt upload and preview page."""
        return render_template("upload.html")

    @application.get("/dashboard/monthly.csv")
    def download_monthly_spending():
        """Download the monthly spending totals as a CSV file."""
        try:
            receipts = application.extensions["receipts"].find(
                owner_filter(), {"_id": 0, "date": 1, "total_cents": 1}
            )
            monthly_rows, _ = spending_summary_rows(receipts)
        except PyMongoError:
            return jsonify(error="Could not load receipts. Please try again."), 503

        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["month", "total_usd"])
        for row in monthly_rows:
            writer.writerow([row["month"], row["amount"]])

        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="monthly-spending.csv"'
            },
        )

    @application.errorhandler(413)
    def image_too_large(_error):
        """Return a readable error when an upload exceeds the limit."""
        return jsonify(error="The image exceeds 5 MB."), 413

    @application.post("/api/receipts/scan")
    def scan_receipt():
        """Forward raw image bytes and return the OCR result."""
        if request.mimetype not in {"image/png", "image/jpeg"}:
            return jsonify(error="Choose a PNG or JPEG image."), 415

        image = request.get_data()
        if not image:
            return jsonify(error="Choose a receipt image first."), 400

        try:
            with requests.post(
                application.config["OCR_URL"],
                data=image,
                headers={"Content-Type": request.mimetype},
                timeout=(3, 40),
                allow_redirects=False,
            ) as response:
                payload = response.json()
                if not isinstance(payload, dict):
                    raise ValueError("Expected a JSON object")
                status = response.status_code
        except requests.exceptions.Timeout:
            return jsonify(error="Scanning timed out. Please try again."), 504
        except ValueError:
            return jsonify(error="The OCR service returned an invalid response."), 502
        except requests.exceptions.RequestException:
            return jsonify(error="The OCR service is unavailable."), 503

        return jsonify(payload), status

    @application.get("/dashboard")
    def expense_dashboard():
        """Render monthly totals and optionally filter the category chart."""
        selected_month = request.args.get("month", "")
        if selected_month:
            try:
                valid_date(f"{selected_month}-01")
            except ValueError:
                return (
                    render_template(
                        "dashboard.html", load_error="Choose a month in YYYY-MM format."
                    ),
                    400,
                )

        try:
            receipts = application.extensions["receipts"].find(
                owner_filter(), {"_id": 0, "date": 1, "total_cents": 1, "category": 1}
            )
            monthly_rows, category_rows = spending_summary_rows(
                receipts, selected_month
            )
        except PyMongoError:
            return (
                render_template(
                    "dashboard.html",
                    load_error="Could not load receipts. Please try again.",
                ),
                503,
            )

        return render_template(
            "dashboard.html",
            monthly_totals=monthly_rows,
            category_totals=category_rows,
            selected_month=selected_month,
        )

    return application


app = create_app()
