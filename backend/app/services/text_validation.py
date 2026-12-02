"""Validation and bounded decoding for Phase 5 Text & Context Notes."""

from __future__ import annotations

import codecs
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.core.config import Settings
from app.core.errors import PayloadTooLargeError, ValidationFailedError

UTF8_BOM_BYTES = b"\xef\xbb\xbf"
UTF16_LE_BOM = b"\xff\xfe"
UTF16_BE_BOM = b"\xfe\xff"
UTF32_BE_BOM = b"\x00\x00\xfe\xff"

ALLOWED_UPLOAD_MIME_TYPES = {
    "",
    "text/plain",
    "application/octet-stream",
}


@dataclass(frozen=True)
class ValidatedTextInput:
    """Validated, UTF-8 decoded plain text together with raw-byte provenance."""

    input_mode: Literal["pasted_text", "file_upload"]
    raw_bytes: bytes
    extracted_text: str
    encoding_detected: Literal["utf-8", "utf-8-bom"]
    bom_present: bool
    original_filename: str | None


def _normalize_mime(declared_content_type: str | None) -> str:
    if not declared_content_type:
        return ""
    return declared_content_type.split(";", 1)[0].strip().lower()


def _validate_txt_file_metadata(
    filename: str | None,
    declared_content_type: str | None,
) -> None:
    """Ensure uploaded files use .txt extension and plain-text compatible MIME."""
    safe_name = (filename or "").strip()
    if safe_name:
        ext = Path(safe_name).suffix.lower()
        if ext != ".txt":
            raise ValidationFailedError(
                f"Unsupported file extension '{ext or 'none'}'. Only UTF-8 .txt plain-text uploads are supported.",
                code="unsupported_text_format",
            )

    mime = _normalize_mime(declared_content_type)
    if mime not in ALLOWED_UPLOAD_MIME_TYPES:
        raise ValidationFailedError(
            f"Unsupported MIME type '{mime}'. Only UTF-8 text/plain .txt files are accepted.",
            code="unsupported_text_format",
        )


def _decode_utf8_strict(raw_bytes: bytes) -> tuple[str, Literal["utf-8", "utf-8-bom"], bool]:
    """Decode strict UTF-8 or UTF-8 BOM bytes, rejecting binary/non-UTF-8 content."""
    if raw_bytes.startswith(UTF32_BE_BOM) or raw_bytes.startswith((UTF16_LE_BOM, UTF16_BE_BOM)):
        raise ValidationFailedError(
            "Unsupported Unicode encoding (UTF-16/UTF-32 BOM detected). Only UTF-8 and UTF-8 BOM are supported.",
            code="unsupported_encoding",
        )

    if b"\x00" in raw_bytes:
        raise ValidationFailedError(
            "Binary or NUL-byte content detected and rejected safely.",
            code="binary_content_rejected",
        )

    bom_present = raw_bytes.startswith(UTF8_BOM_BYTES)
    payload_bytes = raw_bytes[len(UTF8_BOM_BYTES) :] if bom_present else raw_bytes
    encoding_detected: Literal["utf-8", "utf-8-bom"] = "utf-8-bom" if bom_present else "utf-8"

    try:
        decoded = codecs.decode(payload_bytes, "utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValidationFailedError(
            "Input bytes are not valid UTF-8 plain text.",
            code="malformed_utf8",
        ) from exc

    return decoded, encoding_detected, bom_present


def validate_text_bytes(
    raw_bytes: bytes,
    *,
    filename: str | None,
    declared_content_type: str | None,
    settings: Settings,
) -> ValidatedTextInput:
    """Validate an uploaded TXT file against size, encoding, binary, and char limits."""
    _validate_txt_file_metadata(filename, declared_content_type)

    if not raw_bytes:
        raise ValidationFailedError("Uploaded text file is empty (0 bytes).", code="empty_file")

    if len(raw_bytes) > settings.max_text_upload_bytes:
        raise PayloadTooLargeError(
            f"Uploaded text file exceeds the {settings.max_text_upload_bytes // (1024 * 1024)} MB limit."
        )

    extracted_text, encoding_detected, bom_present = _decode_utf8_strict(raw_bytes)

    if not extracted_text or not extracted_text.strip():
        raise ValidationFailedError(
            "Text file contains no readable non-whitespace characters.",
            code="empty_text",
        )

    if len(extracted_text) > settings.max_text_characters:
        raise ValidationFailedError(
            f"Extracted text length ({len(extracted_text):,} characters) exceeds the maximum limit of {settings.max_text_characters:,} characters.",
            code="character_limit_exceeded",
        )

    return ValidatedTextInput(
        input_mode="file_upload",
        raw_bytes=raw_bytes,
        extracted_text=extracted_text,
        encoding_detected=encoding_detected,
        bom_present=bom_present,
        original_filename=Path(filename).name if filename else "uploaded_note.txt",
    )


def validate_pasted_text(
    text: str,
    *,
    settings: Settings,
) -> ValidatedTextInput:
    """Validate pasted UTF-8 text against byte size, emptiness, and char limits."""
    try:
        raw_bytes = text.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValidationFailedError(
            "Pasted text contains invalid surrogate codepoints and cannot be encoded as UTF-8.",
            code="malformed_utf8",
        ) from exc

    if not raw_bytes or not text.strip():
        raise ValidationFailedError(
            "Pasted text input is empty or contains only whitespace.",
            code="empty_text",
        )

    if len(raw_bytes) > settings.max_text_upload_bytes:
        raise PayloadTooLargeError(
            f"Pasted text payload exceeds the {settings.max_text_upload_bytes // (1024 * 1024)} MB limit."
        )

    if b"\x00" in raw_bytes:
        raise ValidationFailedError(
            "NUL characters are not permitted in plain-text analysis input.",
            code="binary_content_rejected",
        )

    bom_present = text.startswith("\ufeff")
    extracted_text = text[1:] if bom_present else text
    if not extracted_text.strip():
        raise ValidationFailedError(
            "Text input contains only BOM/whitespace with no readable characters.",
            code="empty_text",
        )

    if len(extracted_text) > settings.max_text_characters:
        raise ValidationFailedError(
            f"Text length ({len(extracted_text):,} characters) exceeds the maximum limit of {settings.max_text_characters:,} characters.",
            code="character_limit_exceeded",
        )

    return ValidatedTextInput(
        input_mode="pasted_text",
        raw_bytes=raw_bytes,
        extracted_text=extracted_text,
        encoding_detected="utf-8-bom" if bom_present else "utf-8",
        bom_present=bom_present,
        original_filename=None,
    )
