"""Username accounts, signed sessions, and request protection."""

from datetime import datetime, timezone
from hmac import compare_digest
import re
from secrets import token_urlsafe

from flask import Blueprint, current_app, g, jsonify, redirect, render_template
from flask import request, session, url_for
from pymongo.errors import DuplicateKeyError, PyMongoError
from werkzeug.security import check_password_hash, generate_password_hash

auth = Blueprint("auth", __name__)
USERNAME = re.compile(r"[A-Za-z0-9_]{3,32}")
DUMMY_HASH = generate_password_hash(token_urlsafe(32))


def csrf_token():
    """Give forms and same-origin API calls a token tied to this session."""
    if "csrf_token" not in session:
        session["csrf_token"] = token_urlsafe(32)
    return session["csrf_token"]


def owner_filter():
    """Never take receipt ownership from request data."""
    return {"owner_id": g.user_id}


@auth.app_context_processor
def template_helpers():
    """Expose the CSRF token to the existing Jinja pages."""
    return {"csrf_token": csrf_token}


@auth.before_app_request
def protect_request():
    """Require login for private routes and CSRF tokens for every write."""
    if request.endpoint in {None, "static"}:
        return None
    g.user_id = session.get("user_id")
    is_api = request.path.startswith("/api/")
    if not g.user_id and request.endpoint not in {"auth.login", "auth.register"}:
        if is_api:
            return jsonify(error="Please reload the page and log in."), 401
        return redirect(url_for("auth.login"))
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        supplied = (
            request.headers.get("X-CSRF-Token", "")
            if is_api
            else request.form.get("csrf_token", "")
        )
        expected = session.get("csrf_token", "")
        if not expected or not compare_digest(supplied.encode(), expected.encode()):
            error = "This page expired. Reload it and try again."
            if is_api:
                return jsonify(error=error), 403
            return render_template("auth.html", error=error), 400
    return None


@auth.after_app_request
def private_response(response):
    """Keep account pages and private receipts out of shared caches."""
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    return response


def start_session(user):
    """Replace the anonymous session after successful authentication."""
    session.clear()
    session.permanent = True
    session.update(user_id=user["_id"], username=user["username"])
    return redirect(url_for("upload_receipt"))


@auth.route("/register", methods=["GET", "POST"])
def register():
    """Create one account atomically with a hashed password."""
    if session.get("user_id"):
        return redirect(url_for("upload_receipt"))
    error, status = None, 200
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not USERNAME.fullmatch(username):
            error = "Use 3–32 letters, numbers, or underscores for your username."
        elif not 8 <= len(password) <= 128:
            error = "Use a password between 8 and 128 characters."
        elif password != request.form.get("confirm_password"):
            error = "The passwords do not match."
        if error:
            status = 400
        else:
            user = {
                "_id": username.lower(),
                "username": username,
                "password_hash": generate_password_hash(password),
                "created_at": datetime.now(timezone.utc),
            }
            try:
                current_app.extensions["users"].insert_one(user)
                return start_session(user)
            except DuplicateKeyError:
                error, status = "That username is already taken.", 409
            except PyMongoError:
                error, status = "Accounts are unavailable. Please try again.", 503
    return render_template("auth.html", error=error), status


@auth.route("/login", methods=["GET", "POST"])
def login():
    """Verify credentials without revealing which usernames exist."""
    if session.get("user_id"):
        return redirect(url_for("upload_receipt"))
    error, status = None, 200
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not USERNAME.fullmatch(username) or not 1 <= len(password) <= 128:
            error, status = "Incorrect username or password.", 401
        else:
            try:
                user = current_app.extensions["users"].find_one(
                    {"_id": username.lower()}
                )
                matched = check_password_hash(
                    user["password_hash"] if user else DUMMY_HASH, password
                )
                if user and matched:
                    return start_session(user)
                error, status = "Incorrect username or password.", 401
            except PyMongoError:
                error, status = "Accounts are unavailable. Please try again.", 503
    return render_template("auth.html", error=error), status


@auth.post("/logout")
def logout():
    """End the signed-in session through a CSRF-protected POST."""
    session.clear()
    return redirect(url_for("auth.login"))
