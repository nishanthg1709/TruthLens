"""Tests for image validation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image

from app.core.config import Settings
from app.core.errors import PayloadTooLargeError, ValidationFailedError
from app.services.validation import validate_image
from tests.conftest import make_image_bytes


@pytest.fixture
def strict_settings() -> Settings:
    """Smaller limits to make oversized cases cheap to construct."""
    return Settings(
        max_upload_bytes=1024,
        max_image_dimension=100,
        max_pixel_count=5_000,
    )


def test_valid_jpeg_accepted() -> None:
    data = make_image_bytes(fmt="JPEG", size=(80, 60))
    result = validate_image(data, filename="sample.jpg")
    assert result.format == "JPEG"
    assert result.mime_type == "image/jpeg"
    assert result.width == 80
    assert result.height == 60
    assert result.pixel_count == 4800
    assert result.aspect_ratio == pytest.approx(80 / 60)
    assert result.has_transparency is False


def test_valid_png_accepted() -> None:
    data = make_image_bytes(fmt="PNG", size=(32, 32), mode="RGBA", color=(10, 20, 30, 128))
    result = validate_image(data, filename="sample.png")
    assert result.format == "PNG"
    assert result.mime_type == "image/png"
    assert result.has_transparency is True


def test_valid_webp_accepted() -> None:
    if "WEBP" not in Image.registered_extensions().values() and not hasattr(Image, "SAVE"):
        pytest.skip("WEBP support unavailable")
    try:
        data = make_image_bytes(fmt="WEBP", size=(40, 20))
    except OSError:
        pytest.skip("WEBP encoder unavailable in this Pillow build")
    result = validate_image(data, filename="sample.webp")
    assert result.format == "WEBP"
    assert result.mime_type == "image/webp"
    assert result.aspect_ratio == pytest.approx(2.0)


def test_invalid_file_rejected() -> None:
    with pytest.raises(ValidationFailedError):
        validate_image(b"not-an-image", filename="x.jpg")


def test_empty_file_rejected() -> None:
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_image(b"", filename="empty.jpg")
    assert exc_info.value.code == "empty_file"


def test_corrupted_image_rejected() -> None:
    data = make_image_bytes(fmt="JPEG", size=(20, 20))
    corrupted = data[:20] + b"\x00\x01\x02\xff" + data[40:]
    with pytest.raises(ValidationFailedError):
        validate_image(corrupted, filename="corrupt.jpg")


def test_oversized_file_rejected(strict_settings: Settings) -> None:
    # Valid JPEG bytes padded past the byte limit.
    data = make_image_bytes(fmt="JPEG", size=(16, 16)) + (b"\x00" * 2048)
    with pytest.raises(PayloadTooLargeError):
        validate_image(data, filename="big.jpg", settings=strict_settings)


def test_dimension_limit_enforced(strict_settings: Settings) -> None:
    data = make_image_bytes(fmt="PNG", size=(120, 10))
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_image(data, filename="wide.png", settings=strict_settings)
    assert exc_info.value.code == "dimension_limit"


def test_pixel_limit_enforced(strict_settings: Settings) -> None:
    # 90x90 = 8100 > 5000 pixel limit, but under dimension limit of 100.
    # Pillow may reject via decompression-bomb safeguards before our
    # post-decode pixel_count check; both are valid enforcement paths.
    data = make_image_bytes(fmt="PNG", size=(90, 90))
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_image(data, filename="dense.png", settings=strict_settings)
    assert exc_info.value.code in {"pixel_limit", "decompression_bomb"}


def test_spoofed_extension_rejected() -> None:
    with pytest.raises(ValidationFailedError):
        validate_image(
            b"<html>not an image</html>",
            filename="fake.jpg",
            declared_content_type="image/jpeg",
        )


def test_svg_rejected() -> None:
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>'
    with pytest.raises(ValidationFailedError):
        validate_image(
            svg,
            filename="image.svg",
            declared_content_type="image/svg+xml",
        )

def test_recognized_but_unsupported_image_format_is_rejected_before_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = make_image_bytes(fmt="TIFF", size=(10, 10))
    decode_called = False

    def forbidden_decode(_image: Image.Image) -> None:
        nonlocal decode_called
        decode_called = True
        raise AssertionError("unsupported image format must be rejected before decoding")

    monkeypatch.setattr(Image.Image, "load", forbidden_decode)
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_image(data, filename="unsupported.tiff")
    assert exc_info.value.code == "unsupported_format"
    assert not decode_called


def test_unsupported_image_resource_is_closed_on_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = make_image_bytes(fmt="TIFF", size=(10, 10))
    original_close = Image.Image.close
    closed = False

    def tracked_close(image: Image.Image) -> None:
        nonlocal closed
        closed = True
        original_close(image)

    monkeypatch.setattr(Image.Image, "close", tracked_close)
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_image(data)

    assert exc_info.value.code == "unsupported_format"
    assert closed


def test_decode_failure_closes_image_resource(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = make_image_bytes(fmt="PNG", size=(10, 10))
    original_close = Image.Image.close
    closed = False

    def tracked_close(image: Image.Image) -> None:
        nonlocal closed
        closed = True
        original_close(image)

    def failed_decode(_image: Image.Image) -> None:
        raise OSError("controlled decode failure")

    monkeypatch.setattr(Image.Image, "close", tracked_close)
    monkeypatch.setattr(Image.Image, "load", failed_decode)
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_image(data)

    assert exc_info.value.code == "corrupt_image"
    assert closed


def test_dimensions_are_checked_before_pillow_full_decode(monkeypatch: pytest.MonkeyPatch) -> None:
    data = make_image_bytes(fmt="PNG", size=(10, 10))
    settings = Settings(max_image_dimension=10, max_pixel_count=99)

    def forbidden_decode(_image: Image.Image) -> None:
        raise AssertionError("full image decode must follow the configured pixel-count check")

    monkeypatch.setattr(Image.Image, "load", forbidden_decode)
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_image(data, settings=settings)
    assert exc_info.value.code == "pixel_limit"


def test_pillow_decompression_bomb_errors_are_normalized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.utils import image_io

    def bomb(_data):
        raise Image.DecompressionBombError("sensitive decoder detail")

    monkeypatch.setattr(image_io.Image, "open", bomb)
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_image(b"not decoded")
    assert exc_info.value.code == "decompression_bomb"
    assert "sensitive decoder detail" not in str(exc_info.value)


def test_decompression_bomb_during_decode_closes_image_resource(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = make_image_bytes(fmt="PNG", size=(10, 10))
    original_close = Image.Image.close
    closed = False

    def tracked_close(image: Image.Image) -> None:
        nonlocal closed
        closed = True
        original_close(image)

    def bomb_decode(_image: Image.Image) -> None:
        raise Image.DecompressionBombError("controlled decoder failure")

    monkeypatch.setattr(Image.Image, "close", tracked_close)
    monkeypatch.setattr(Image.Image, "load", bomb_decode)
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_image(data)

    assert exc_info.value.code == "decompression_bomb"
    assert closed


def test_pillow_global_pixel_limit_is_not_modified_per_request() -> None:
    original_limit = Image.MAX_IMAGE_PIXELS
    data = make_image_bytes(fmt="PNG", size=(20, 20))
    validate_image(data)
    assert Image.MAX_IMAGE_PIXELS == original_limit


def test_concurrent_validation_uses_request_local_pixel_limits() -> None:
    image = make_image_bytes(fmt="PNG", size=(20, 20))
    allowed_settings = Settings(max_image_dimension=100, max_pixel_count=1000)
    restricted_settings = Settings(max_image_dimension=100, max_pixel_count=300)

    def validate(settings: Settings) -> str:
        try:
            validate_image(image, settings=settings)
            return "accepted"
        except ValidationFailedError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        allowed = pool.submit(validate, allowed_settings)
        restricted = pool.submit(validate, restricted_settings)
        assert allowed.result() == "accepted"
        assert restricted.result() == "pixel_limit"
