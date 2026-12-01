"""Read small receipt images without losing dates or selecting till metadata."""

from pathlib import Path

import pytest
from PIL import ExifTags, Image, ImageOps

from receipts.ocr import scan_receipt
from receipts.parser import parse_receipt

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    "metadata",
    ["Store: 7035 | Register: 11", "Store: #7035", "Store: 7035 Register: 11"],
)
def test_store_number_does_not_replace_printed_merchant(metadata):
    """A numbered location is metadata even when followed by a register name."""
    text = f"Wendy's #503\n2847 Main Street\n{metadata}\nDate: 11/21/2024"
    fields = parse_receipt(text)
    assert fields["merchant"] == "Wendy's #503"
    assert fields["date"] == "2024-11-21"
    assert parse_receipt(f"{metadata}\nDate: 11/21/2024")["merchant"] is None


def test_readable_store_name_can_follow_duplicate_logo_text():
    """Prefer the fuller printed spelling when a logo repeats the same name."""
    text = "Wendys\nWendy's #503\nStore: 7035 | Register: 11\n11/21/2024"
    assert parse_receipt(text)["merchant"] == "Wendy's #503"
    assert parse_receipt("Wendy's #503\nWendys\nTOTAL $1.00")["merchant"] == (
        "Wendy's #503"
    )


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("14,77", 1477),
        ("1,03", 103),
        ("0,00", 0),
        ("2,930,00", 293000),
        ("2 ,930,00", 293000),
        ("3, 190,06", 319006),
    ],
)
def test_decimal_comma_in_labeled_summary(printed, expected):
    """OCR can confuse a decimal dot with a comma on a US receipt."""
    fields = parse_receipt(f"Subtotal ${printed}\nTax\n${printed}\nTOTAL ${printed}")
    assert fields["subtotal_cents"] == expected
    assert fields["tax_cents"] == expected
    assert fields["total_cents"] == expected


@pytest.mark.parametrize("printed", ["1,234", "14,7", "14,777", "1,23,45"])
def test_incomplete_or_malformed_amount_is_not_guessed(printed):
    """Only clearly printed two-digit fractional amounts can fill a field."""
    assert parse_receipt(f"TOTAL ${printed}")["total_cents"] is None


def test_comma_in_tax_rate_is_not_part_of_the_amount():
    """The OCR rate uses three decimal places, while the amount uses two."""
    assert parse_receipt("Sales Tax (8,875%) $260.06")["tax_cents"] == 26006


def test_small_wendys_image_fields():
    """The original failing image must work through the real OCR engine."""
    image = FIXTURES / "wendys-small.png"
    original_bytes = image.read_bytes()
    fields = scan_receipt(image)
    assert fields["merchant"].startswith(("Wendy's", "Wendy’s"))
    assert fields["date"] == "2024-11-21"
    assert fields["subtotal_cents"] == 1477
    assert fields["tax_cents"] == 103
    assert fields["total_cents"] == 1580
    assert "11/21/2024" in fields["raw_text"]
    assert image.read_bytes() == original_bytes


def test_small_jpeg_year_and_grouped_amounts():
    """Improved recognition is not specific to one merchant or file format."""
    fields = scan_receipt(FIXTURES / "luxury-store-small.jpg")
    assert fields["merchant"] == "LOUIS VUITTON"
    assert fields["date"] == "2024-01-15"
    assert fields["subtotal_cents"] == 293000
    assert fields["tax_cents"] == 26006
    assert fields["total_cents"] == 319006


def test_small_camera_jpeg_uses_display_width(tmp_path):
    """A rotated narrow photo still needs the same small-text enlargement."""
    with Image.open(FIXTURES / "luxury-store-small.jpg") as upright:
        with upright.transpose(Image.Transpose.ROTATE_90) as stored:
            exif = Image.Exif()
            exif[ExifTags.Base.Orientation] = 6
            path = tmp_path / "camera.jpg"
            stored.save(path, quality=95, exif=exif)
    assert scan_receipt(path)["date"] == "2024-01-15"


def test_small_transparent_png_keeps_white_receipt_background(tmp_path):
    """Transparent white paper must not turn black during grayscale conversion."""
    with Image.open(FIXTURES / "wendys-small.png") as original:
        with ImageOps.grayscale(original) as gray, ImageOps.invert(gray) as alpha:
            with Image.new("RGBA", original.size, (0, 0, 0, 0)) as transparent:
                transparent.putalpha(alpha)
                path = tmp_path / "transparent.png"
                transparent.save(path)
    assert scan_receipt(path)["date"] == "2024-11-21"
