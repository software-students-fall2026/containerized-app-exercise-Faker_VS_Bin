"""Scan camera JPEGs in the orientation shown by a photo viewer."""

import io
import json
from pathlib import Path
from unittest.mock import Mock

from PIL import ExifTags, Image
import pytest

from receipts.api import application
from receipts.ocr import ReceiptOCRError, scan_receipt

SAMPLE = Path(__file__).parent / "fixtures" / "corner-deli.png"
# Store the upright fixture in the inverse of each EXIF display transform.
ENCODE_AS = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_90,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_270,
}


def camera_photo(orientation):
    """Create a camera-style JPEG from the same printed receipt for every case."""
    with Image.open(SAMPLE) as original, original.convert("RGB") as upright:
        transform = ENCODE_AS.get(orientation)
        stored = upright.copy() if transform is None else upright.transpose(transform)
        with stored:
            exif = Image.Exif()
            if orientation is not None:
                exif[ExifTags.Base.Orientation] = orientation
            buffer = io.BytesIO()
            stored.save(buffer, format="JPEG", quality=95, exif=exif)
            return buffer.getvalue()


@pytest.mark.parametrize("orientation", [None, 1, 2, 3, 4, 5, 6, 7, 8, 99])
def test_read_displayed_orientation(tmp_path, orientation):
    """Mirrored and rotated receipts produce the same fields as an upright JPEG."""
    image = tmp_path / "receipt.jpg"
    data = camera_photo(orientation)
    image.write_bytes(data)
    result = scan_receipt(image)
    assert result["merchant"] == "CORNER DELI"
    assert result["date"] == "2026-11-25"
    assert result["total_cents"] == 1875
    assert result["subtotal_cents"] == 1722
    assert "CORNER DELI" in result["raw_text"]
    assert image.read_bytes() == data


def test_upload_tagged_jpeg():
    """The upload endpoint also scans the displayed orientation without a filename."""
    data = camera_photo(6)
    environ = {
        "PATH_INFO": "/ocr",
        "REQUEST_METHOD": "POST",
        "CONTENT_TYPE": "image/jpeg",
        "CONTENT_LENGTH": str(len(data)),
        "wsgi.input": io.BytesIO(data),
    }
    start_response = Mock()
    body = b"".join(application(environ, start_response))
    assert start_response.call_args.args[0].startswith("200 ")
    assert json.loads(body)["tax_cents"] == 153


def test_damaged_jpeg_reports_input_error(tmp_path):
    """A truncated JPEG signature is reported through the normal OCR error path."""
    image = tmp_path / "broken.jpg"
    image.write_bytes(b"\xff\xd8\xff")
    with pytest.raises(ReceiptOCRError, match="Could not read the JPEG"):
        scan_receipt(image)
