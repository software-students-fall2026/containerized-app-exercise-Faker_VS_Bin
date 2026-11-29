"""Check the receipt page and the assets it needs through Flask's HTTP client."""

from html.parser import HTMLParser


class PageElements(HTMLParser):
    """Collect tag attributes without depending on whitespace or attribute order."""

    def __init__(self, html):
        super().__init__()
        self.elements = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


def test_upload_page_renders_html(client):
    """The landing page must render successfully, including its Jinja template."""
    response = client.get("/")

    assert response.status_code == 200
    assert response.mimetype == "text/html"


def test_upload_page_contains_editable_receipt_controls(client):
    """Users need an image picker and editable receipt fields on the served page."""
    page = PageElements(client.get("/").get_data(as_text=True))
    image_inputs = [
        attrs
        for tag, attrs in page.elements
        if tag == "input" and attrs.get("type") == "file"
    ]
    assert len(image_inputs) == 1
    assert set(image_inputs[0]["accept"].split(",")) == {"image/png", "image/jpeg"}
    assert any(tag == "form" for tag, _ in page.elements)

    editable_fields = {
        attrs.get("name")
        for tag, attrs in page.elements
        if tag in {"input", "select", "textarea"}
        and "readonly" not in attrs
        and "disabled" not in attrs
    }
    assert {"merchant", "date", "subtotal", "tax", "total", "category"}.issubset(
        editable_fields
    )


def test_upload_page_scripts_are_available(client):
    """Follow rendered script URLs so missing or mispackaged assets fail a test."""
    page = PageElements(client.get("/").get_data(as_text=True))
    script_urls = [
        attrs["src"]
        for tag, attrs in page.elements
        if tag == "script" and "src" in attrs
    ]
    assert script_urls

    for url in script_urls:
        response = client.get(url)
        assert response.status_code == 200, url
        assert response.mimetype in {"text/javascript", "application/javascript"}
        assert response.data.strip(), url
