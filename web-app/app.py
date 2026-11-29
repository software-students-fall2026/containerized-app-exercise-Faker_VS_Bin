"""Flask upload page and MongoDB configuration for receipt storage."""

import os
from flask import Flask, render_template
from pymongo import MongoClient


def create_app(config=None, collection=None):
    """Build an app and configure its receipt collection."""
    application = Flask(__name__)
    application.config.from_mapping(
        MONGO_URI=os.environ.get("MONGO_URI", "mongodb://localhost:27017"),
        MONGO_DB=os.environ.get("MONGO_DB", "receipt_tracker"),
        MAX_CONTENT_LENGTH=65536,
    )
    application.config.update(config or {})
    if collection is None:
        mongo = MongoClient(
            application.config["MONGO_URI"],
            serverSelectionTimeoutMS=3000,
            connectTimeoutMS=3000,
            socketTimeoutMS=5000,
            connect=False,
        )
        application.extensions["mongo_client"] = mongo
        collection = mongo[application.config["MONGO_DB"]]["receipts"]
    application.extensions["receipts"] = collection

    @application.get("/")
    def upload_receipt():
        """Render the existing receipt upload and preview page."""
        return render_template("upload.html")

    return application


app = create_app()
