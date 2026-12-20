"""Validate and canonicalize an image once for all perception providers."""
import base64
import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError
from app.core.cache import compute_sha256

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_DECODED_PIXELS = 25_000_000
DEFAULT_MAX_DIMENSION = 1280
PREPROCESS_VERSION = "2"


class ImageValidationError(ValueError):
    pass


@dataclass(frozen=True)
class PreprocessedImage:
    sha256: str
    width: int
    height: int
    jpeg_bytes: bytes
    base64_str: str
    original_width: int | None = None
    original_height: int | None = None
    original_exif_orientation: int = 1
    raw_image_width: int | None = None
    raw_image_height: int | None = None

    @property
    def source_to_processed_scale_x(self) -> float:
        return self.width / (self.original_width or self.width)

    @property
    def source_to_processed_scale_y(self) -> float:
        return self.height / (self.original_height or self.height)


def validate_and_preprocess_image(
    raw_bytes: bytes,
    max_dimension: int = DEFAULT_MAX_DIMENSION,
    max_bytes: int = MAX_UPLOAD_BYTES,
) -> PreprocessedImage:
    if not raw_bytes:
        raise ImageValidationError("Uploaded image is empty.")
    if max_bytes <= 0 or max_dimension <= 0:
        raise ImageValidationError("Invalid preprocessing limits.")
    if len(raw_bytes) > max_bytes:
        raise ImageValidationError("Image exceeds upload size limit.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw_bytes)) as source:
                if source.format not in ALLOWED_FORMATS:
                    raise ImageValidationError("Unsupported image format.")
                raw_w, raw_h = source.size
                if raw_w * raw_h > MAX_DECODED_PIXELS:
                    raise ImageValidationError("Image exceeds decoded pixel limit.")
                orientation = source.getexif().get(274, 1)
                orientation = orientation if isinstance(orientation, int) and 1 <= orientation <= 8 else 1
                img = ImageOps.exif_transpose(source)
                original_w, original_h = img.size
                if "A" in img.getbands() or "transparency" in img.info:
                    rgba = img.convert("RGBA")
                    bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                    img = Image.alpha_composite(bg, rgba).convert("RGB")
                else:
                    img = img.convert("RGB")
                if max(img.size) > max_dimension:
                    img.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)
                width, height = img.size
                # A fresh image prevents source metadata from being carried forward.
                clean = Image.new("RGB", (width, height))
                clean.paste(img)
                out = io.BytesIO()
                clean.save(out, format="JPEG", quality=90, optimize=True)
                jpeg_bytes = out.getvalue()
    except ImageValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError,
            Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ImageValidationError("Invalid, corrupted or oversized image.") from exc
    return PreprocessedImage(
        sha256=compute_sha256(jpeg_bytes),
        width=width, height=height, jpeg_bytes=jpeg_bytes,
        base64_str=base64.b64encode(jpeg_bytes).decode("ascii"),
        original_width=original_w, original_height=original_h,
        original_exif_orientation=orientation,
        raw_image_width=raw_w, raw_image_height=raw_h,
    )
