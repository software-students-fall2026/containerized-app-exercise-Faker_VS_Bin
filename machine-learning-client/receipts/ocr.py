"""Read a receipt image with Tesseract and parse the recognized text."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile

from PIL import ExifTags, Image, ImageOps
from pymongo.errors import PyMongoError

from receipts.parser import parse_receipt
from receipts.storage import save_scan


class ReceiptOCRError(Exception):
    """The OCR engine could not produce receipt text."""


class EngineUnavailable(ReceiptOCRError):
    """The Tesseract executable is missing."""


class ScanTimeout(ReceiptOCRError):
    """The engine exceeded its time budget."""


IMAGE_SIGNATURES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}


def _ocr_input(image, stack):
    """Orient camera photos and enlarge small receipt text before recognition."""
    header = image.read(8)
    image.seek(0)
    image_format = next(
        (
            media_type.split("/")[1].upper()
            for media_type, signature in IMAGE_SIGNATURES.items()
            if header.startswith(signature)
        ),
        None,
    )
    if image_format is None:
        raise ReceiptOCRError("Use a PNG or JPEG receipt image.")

    try:
        photo = stack.enter_context(Image.open(image, formats=[image_format]))
        orientation = photo.getexif().get(ExifTags.Base.Orientation)
        display_width = photo.height if orientation in range(5, 9) else photo.width
        # Upsampling already readable text can reduce accuracy. Bound expansion
        # for unusually tall images as well as keeping larger scans untouched.
        enlarge = display_width < 500 and photo.width * photo.height * 9 <= 20_000_000
        if orientation not in range(2, 9) and not enlarge:
            image.seek(0)
            return image

        # Tesseract accepts a grayscale PGM stream, without copying EXIF metadata.
        photo.draft("L", photo.size)
        ImageOps.exif_transpose(photo, in_place=True)
        if "A" in photo.getbands() or "transparency" in photo.info:
            rgba = stack.enter_context(photo.convert("RGBA"))
            photo = stack.enter_context(Image.new("RGBA", photo.size, "white"))
            photo.alpha_composite(rgba)
        grayscale = stack.enter_context(photo.convert("L"))
        if enlarge:
            grayscale = stack.enter_context(
                grayscale.resize(
                    (grayscale.width * 3, grayscale.height * 3),
                    Image.Resampling.LANCZOS,
                )
            )
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        message = (
            "Could not read the JPEG receipt image."
            if image_format == "JPEG"
            else "Tesseract could not read the PNG receipt image."
        )
        raise ReceiptOCRError(message) from exc

    pixels = stack.enter_context(TemporaryFile())
    grayscale.save(pixels, format="PPM")
    pixels.seek(0)
    return pixels


def extract_text(image_path: str | Path) -> str:
    """Recognize an English receipt in a PNG or JPEG file."""
    # The child reads the same file descriptor, so its offset must match seek(0).
    with ExitStack() as stack:
        image = stack.enter_context(Path(image_path).open("rb", buffering=0))
        source = _ocr_input(image, stack)
        try:
            result = subprocess.run(
                ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "6"],
                stdin=source,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=True,
                timeout=30,
            )
        except FileNotFoundError as exc:
            raise EngineUnavailable("Install Tesseract and add it to PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            raise ScanTimeout("OCR timed out after 30 seconds.") from exc
        except subprocess.CalledProcessError as exc:
            raise ReceiptOCRError(
                "Tesseract could not read the image. Check the file and English model."
            ) from exc

    text = result.stdout.strip()
    if not text:
        raise ReceiptOCRError("No text recognized. Try a clearer receipt image.")
    return text


def scan_receipt(image_path: str | Path) -> dict[str, str | int | None]:
    """Return recognized text alongside the existing parser's review fields."""
    text = extract_text(image_path)
    result = {"raw_text": text, **parse_receipt(text)}
    save_scan(result)
    return result


def main() -> int:
    """Scan one receipt from the command line and print JSON."""
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("image", type=Path, help="path to a PNG or JPEG receipt")
    args = cli.parse_args()
    try:
        result = scan_receipt(args.image)
    except PyMongoError:
        print(
            "Could not save the scan. Check the database connection.", file=sys.stderr
        )
        return 1
    except (OSError, ReceiptOCRError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
