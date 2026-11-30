"""Serve the receipt scanner to the web app over HTTP."""

import argparse
from http import HTTPStatus
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from wsgiref.simple_server import make_server

from pymongo.errors import PyMongoError

from receipts.ocr import (
    IMAGE_SIGNATURES,
    EngineUnavailable,
    ReceiptOCRError,
    ScanTimeout,
    scan_receipt,
)

MAX_IMAGE_BYTES = 5_000_000


class InvalidUpload(ValueError):
    """An expected HTTP error that the uploader can correct."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _read_upload(environ):
    media_type = environ.get("CONTENT_TYPE", "").partition(";")[0].strip().lower()
    if media_type not in IMAGE_SIGNATURES:
        raise InvalidUpload(
            HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Use image/png or image/jpeg."
        )

    length = environ.get("CONTENT_LENGTH", "")
    if not length:
        raise InvalidUpload(HTTPStatus.LENGTH_REQUIRED, "Provide Content-Length.")
    if not length.isascii() or not length.isdecimal():
        raise InvalidUpload(HTTPStatus.BAD_REQUEST, "Invalid Content-Length.")
    digits = length.lstrip("0") or "0"
    if len(digits) > len(str(MAX_IMAGE_BYTES)) or int(digits) > MAX_IMAGE_BYTES:
        raise InvalidUpload(
            HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "The image exceeds 5 MB."
        )

    size = int(digits)
    if not size:
        raise InvalidUpload(HTTPStatus.BAD_REQUEST, "The image is empty.")
    data = environ["wsgi.input"].read(size)
    if len(data) != size:
        raise InvalidUpload(HTTPStatus.BAD_REQUEST, "Incomplete image upload.")
    if not data.startswith(IMAGE_SIGNATURES[media_type]):
        raise InvalidUpload(
            HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Image type does not match Content-Type."
        )
    return data


def _scan_upload(environ):
    try:
        data = _read_upload(environ)
        with TemporaryDirectory() as folder:
            image = Path(folder) / "receipt"
            image.write_bytes(data)
            return HTTPStatus.OK, scan_receipt(image)
    except InvalidUpload as exc:
        return exc.status, {"error": str(exc)}
    except (EngineUnavailable, PyMongoError) as exc:
        message = (
            "The OCR engine is unavailable."
            if isinstance(exc, EngineUnavailable)
            else "Could not save the scan. Please try again."
        )
        return HTTPStatus.SERVICE_UNAVAILABLE, {"error": message}
    except ScanTimeout as exc:
        return HTTPStatus.GATEWAY_TIMEOUT, {"error": str(exc)}
    except ReceiptOCRError as exc:
        return HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(exc)}
    except OSError:
        return HTTPStatus.INTERNAL_SERVER_ERROR, {
            "error": "Could not process the upload."
        }


def application(environ, start_response):
    """Accept raw PNG/JPEG bytes at POST /ocr and return a JSON draft."""
    headers = [("Content-Type", "application/json"), ("Cache-Control", "no-store")]
    if environ["PATH_INFO"] != "/ocr":
        status, payload = HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint."}
    elif environ["REQUEST_METHOD"] != "POST":
        headers.append(("Allow", "POST"))
        status, payload = HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Use POST."}
    else:
        status, payload = _scan_upload(environ)

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers.append(("Content-Length", str(len(body))))
    start_response(f"{status.value} {status.phrase}", headers)
    return [] if environ["REQUEST_METHOD"] == "HEAD" else [body]


def main():
    """Start the internal OCR service, bound to loopback by default."""
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--host", default="127.0.0.1")
    cli.add_argument("--port", type=int, default=8001)
    options = cli.parse_args()
    with make_server(options.host, options.port, application) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
