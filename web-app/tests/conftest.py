"""Provide the Flask application to pytest-flask's client fixture."""

import pytest

from app import app as receipt_app


@pytest.fixture(name="app")
def app_fixture(monkeypatch):
    """Enable testing for each test and restore the original config afterward."""
    monkeypatch.setitem(receipt_app.config, "TESTING", True)
    return receipt_app
