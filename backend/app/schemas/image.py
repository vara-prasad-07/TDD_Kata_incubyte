"""Decode an optional image data URL and keep only resized, static pixels."""

from base64 import b64decode
from io import BytesIO

from PIL import Image, ImageOps


def event_image(value: str | None) -> bytes | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 4 * 1024 * 1024 + 23:
        raise ValueError("Choose a photo up to 3 MiB.")
    prefix, _, payload = value.partition(",")
    formats = {
        "data:image/" + fmt + ";base64": fmt.upper() for fmt in ("jpeg", "png", "webp")
    }
    if prefix not in formats or len(payload) > 4 * 1024 * 1024:
        raise ValueError("Choose a JPEG, PNG or WebP photo up to 3 MiB.")
    try:
        raw = b64decode(payload, validate=True)
        with Image.open(BytesIO(raw), formats=[formats[prefix]]) as photo:
            if photo.width * photo.height > 16_000_000 or getattr(
                photo, "is_animated", False
            ):
                raise ValueError
            photo.thumbnail((1600, 1600))
            pixels = ImageOps.exif_transpose(photo).convert("RGBA")
            pixels.info.clear()
            result = BytesIO()
            pixels.save(result, format="WEBP", quality=85)
            return result.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ValueError(
            "Choose a valid static JPEG, PNG or WebP up to 16 megapixels."
        ) from None
