"""Authenticated sessions for existing business-logic tests."""


def signed_in_client(application, username="tester"):
    """Give route tests a signed session without disabling request protection."""
    client = application.test_client()
    with client.session_transaction() as saved:
        saved.update(user_id=username, username=username, csrf_token="test-csrf")
    client.environ_base["HTTP_X_CSRF_TOKEN"] = "test-csrf"
    return client


def sign_in_browser(page, application, url):
    """Give isolated browser regression tests the same signed-in session."""
    client = signed_in_client(application)
    cookie = client.get_cookie(application.config["SESSION_COOKIE_NAME"])
    page.context.add_cookies([{"name": cookie.key, "value": cookie.value, "url": url}])
