"""In-memory image I/O helpers."""

from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageFile, UnidentifiedImageError

from app.core.config import Settings
from app.core.errors import ValidationFailedError

# Avoid truncated-image surprises during decode.
ImageFile.LOAD_TRUNCATED_IMAGES = False


FORMAT_TO_MIME: dict[str, str] = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


def open_image(data: bytes, settings: Settings) -> Image.Image:
    """Validate image headers, then fully load a supported image safely.

    Args:
        data: Raw uploaded file bytes.
        settings: Application settings providing pixel limits.

    Returns:
        A loaded Pillow Image instance. Caller should close it when done.

    Raises:
        ValidationFailedError: If the bytes cannot be decoded as a safe image.
    """
    if not data:
        raise ValidationFailedError("Empty file rejected.", code="empty_file")

    image: Image.Image | None = None
    try:
        image = Image.open(BytesIO(data))
        image_format = (image.format or "").upper()
        if image_format == "JPG":
            image_format = "JPEG"
        if image_format not in settings.supported_formats:
            raise ValidationFailedError(
                f"Unsupported image format '{image_format or 'unknown'}'. "
                "Supported formats: JPEG, PNG, WEBP.",
                code="unsupported_format",
            )

        width, height = image.size
        if width > settings.max_image_dimension or height > settings.max_image_dimension:
            raise ValidationFailedError(
                f"Image dimensions {width}x{height} exceed the maximum "
                f"allowed dimension of {settings.max_image_dimension} pixels.",
                code="dimension_limit",
            )
        if width * height > settings.max_pixel_count:
            raise ValidationFailedError(
                f"Image pixel count {width * height:,} exceeds the maximum "
                f"allowed {settings.max_pixel_count:,} pixels.",
                code="pixel_limit",
            )
        image.load()
        return image
    except ValidationFailedError:
        if image is not None:
            image.close()
        raise
    except Image.DecompressionBombError as exc:
        if image is not None:
            image.close()
        raise ValidationFailedError(
            "Image exceeds the maximum allowed pixel count.",
            code="decompression_bomb",
        ) from exc
    except UnidentifiedImageError as exc:
        if image is not None:
            image.close()
        raise ValidationFailedError(
            "File is not a recognized image format.",
            code="unrecognized_image",
        ) from exc
    except (OSError, ValueError) as exc:
        if image is not None:
            image.close()
        raise ValidationFailedError(
            "Image data is corrupt or could not be decoded.",
            code="corrupt_image",
        ) from exc


def mime_for_format(image_format: str | None) -> str | None:
    """Map a Pillow format name to a MIME type, if known."""
    if not image_format:
        return None
    return FORMAT_TO_MIME.get(image_format.upper())


def format_bytes(num_bytes: int) -> str:
    """Return a human-readable file size string."""
    if num_bytes < 0:
        raise ValueError("num_bytes must be non-negative")

    units = ("B", "KB", "MB", "GB", "TB")
    size = float(num_bytes)
    unit_index = 0
    while size >= 1024.0 and unit_index < len(units) - 1:
        size /= 1024.0
        unit_index += 1

    if unit_index == 0:
        return f"{int(size)} B"
    return f"{size:.1f} {units[unit_index]}"


def partition_grid(
    width: int,
    height: int,
    grid_size: tuple[int, int],
) -> list[tuple[int, int, int, int, int, int, str]]:
    """Partition image dimensions into a grid of tiles.

    Guarantees 100% pixel coverage without gaps or overlapping regions.

    Args:
        width: Image width in pixels.
        height: Image height in pixels.
        grid_size: (rows, cols) tile count.

    Returns:
        List of (row, col, x1, y1, x2, y2, region_id) tuples.
    """
    rows, cols = max(1, grid_size[0]), max(1, grid_size[1])
    row_height = height / rows
    col_width = width / cols
    tiles: list[tuple[int, int, int, int, int, int, str]] = []

    for r in range(rows):
        y1 = int(round(r * row_height))
        y2 = height if r == rows - 1 else int(round((r + 1) * row_height))
        for c in range(cols):
            x1 = int(round(c * col_width))
            x2 = width if c == cols - 1 else int(round((c + 1) * col_width))
            region_id = f"r{r}_c{c}"
            tiles.append((r, c, x1, y1, x2, y2, region_id))

    return tiles
