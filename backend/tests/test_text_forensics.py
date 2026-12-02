"""Comprehensive unit, API, security, and cross-modal tests for Phase 5 Text & Context Notes."""

from __future__ import annotations

import hashlib
import unicodedata

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import PayloadTooLargeError, ValidationFailedError
from app.models.schemas import (
    CrossModalCorrelateRequest,
    EvidencePayloadItem,
    TextAnalyzeResponse,
)
from app.services.cross_modal import run_cross_modal_correlation
from app.services.text_analysis import analyze_text_forensics
from app.services.text_validation import validate_pasted_text, validate_text_bytes


# ---------------------------------------------------------------------------
# 1. Input Validation Tests
# ---------------------------------------------------------------------------


def test_validate_pasted_text_accepts_utf8(settings: Settings) -> None:
    validated = validate_pasted_text("Witness saw tram 7 stop at 17:48.", settings=settings)
    assert validated.input_mode == "pasted_text"
    assert validated.encoding_detected == "utf-8"
    assert validated.bom_present is False
    assert validated.extracted_text == "Witness saw tram 7 stop at 17:48."


def test_validate_txt_file_handles_utf8_bom_distinctly_from_raw_bytes(settings: Settings) -> None:
    plain = "Note with UTF-8 BOM."
    raw = b"\xef\xbb\xbf" + plain.encode("utf-8")
    validated = validate_text_bytes(
        raw,
        filename="context.txt",
        declared_content_type="text/plain",
        settings=settings,
    )
    assert validated.input_mode == "file_upload"
    assert validated.encoding_detected == "utf-8-bom"
    assert validated.bom_present is True
    assert validated.extracted_text == plain
    assert validated.raw_bytes == raw


@pytest.mark.parametrize(
    "bad_text",
    ["", "   \n\t  ", "\ufeff   "],
)
def test_empty_or_whitespace_pasted_text_rejected(bad_text: str, settings: Settings) -> None:
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_pasted_text(bad_text, settings=settings)
    assert exc_info.value.code == "empty_text"


def test_empty_txt_file_rejected(settings: Settings) -> None:
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_text_bytes(
            b"",
            filename="empty.txt",
            declared_content_type="text/plain",
            settings=settings,
        )
    assert exc_info.value.code == "empty_file"


@pytest.mark.parametrize(
    ("filename", "mime"),
    [
        ("payload.html", "text/html"),
        ("script.js", "application/javascript"),
        ("binary.exe", "application/octet-stream"),
        ("notes.txt", "application/pdf"),
    ],
)
def test_unsupported_format_and_mime_rejected(
    filename: str,
    mime: str,
    settings: Settings,
) -> None:
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_text_bytes(
            b"plain text",
            filename=filename,
            declared_content_type=mime,
            settings=settings,
        )
    assert exc_info.value.code == "unsupported_text_format"


def test_malformed_utf8_and_binary_nul_rejected(settings: Settings) -> None:
    with pytest.raises(ValidationFailedError) as utf8_err:
        validate_text_bytes(
            b"\xff\xfe\xfd\x80invalid",
            filename="bad.txt",
            declared_content_type="text/plain",
            settings=settings,
        )
    assert utf8_err.value.code in {"malformed_utf8", "unsupported_encoding"}

    with pytest.raises(ValidationFailedError) as nul_err:
        validate_text_bytes(
            b"abc\x00def",
            filename="nul.txt",
            declared_content_type="text/plain",
            settings=settings,
        )
    assert nul_err.value.code == "binary_content_rejected"


def test_file_size_limit_2mb_enforced(settings: Settings) -> None:
    oversized = b"a" * (settings.max_text_upload_bytes + 1)
    with pytest.raises(PayloadTooLargeError):
        validate_text_bytes(
            oversized,
            filename="huge.txt",
            declared_content_type="text/plain",
            settings=settings,
        )


def test_character_limit_100k_enforced(settings: Settings) -> None:
    too_many_chars = "x" * (settings.max_text_characters + 1)
    with pytest.raises(ValidationFailedError) as exc_info:
        validate_pasted_text(too_many_chars, settings=settings)
    assert exc_info.value.code == "character_limit_exceeded"


# ---------------------------------------------------------------------------
# 2. Forensic Analysis, Unicode, Provenance & Limitations Tests
# ---------------------------------------------------------------------------


def test_provenance_distinguishes_original_and_normalized_hashes(settings: Settings) -> None:
    # Decomposed 'e' + combining acute accent differs from NFC canonical bytes
    nfd_text = unicodedata.normalize("NFD", "Café statement at noon.")
    raw_bytes = nfd_text.encode("utf-8")
    validated = validate_pasted_text(nfd_text, settings=settings)

    result = analyze_text_forensics(
        validated,
        client_sha256=hashlib.sha256(raw_bytes).hexdigest(),
        source_label="Investigator Field Note",
        claimed_timestamp="2026-11-18T12:00:00Z",
        claimed_context="Collected from public post",
    )

    assert result.provenance.original_bytes_sha256 == hashlib.sha256(raw_bytes).hexdigest()
    assert result.provenance.normalized_representation_sha256 != result.provenance.original_bytes_sha256
    assert result.provenance.hash_integrity_status == "VERIFIED"
    assert result.provenance.matches_client_hash is True
    assert result.unicode_analysis.is_nfc_normalized is False
    assert result.unicode_analysis.nfc_delta_chars > 0

    # Provenance separation: user-supplied claims must never be authenticated
    assert result.provenance.user_supplied_metadata.authenticated is False
    assert result.provenance.user_supplied_metadata.trust_status == "UNVERIFIED_USER_CLAIM"
    assert result.provenance.user_supplied_metadata.source_label == "Investigator Field Note"
    assert result.provenance.server_processing_metadata.processed_at_utc.endswith("Z")


def test_unicode_invisible_bidi_and_homoglyph_detection(settings: Settings) -> None:
    # Includes ZWSP (U+200B), RLO BiDi override (U+202E), and Latin+Cyrillic mixed token ('pаypal' with Cyrillic а)
    suspicious = "Check\u200b p\u0430ypal alert\u202e now."
    validated = validate_pasted_text(suspicious, settings=settings)
    result = analyze_text_forensics(validated)

    assert result.unicode_analysis.invisible_char_count >= 1
    assert result.unicode_analysis.bidi_control_count >= 1
    assert result.unicode_analysis.mixed_script_token_count >= 1
    categories = {f.category for f in result.unicode_analysis.findings}
    assert {"zero_width", "bidi_control", "mixed_script_token"} <= categories
    assert result.assessment.status == "REQUIRES_REVIEW"


def test_controls_whitespace_and_structural_observations(settings: Settings) -> None:
    sample = (
        'He said "all clear" at the station.\r\n'
        "He said “all clear” at the station.\n"
        "The quick brown fox jumped.\n"
        "The quick brown fox jumped.\n"
        "The quick brown fox jumped.\n"
        "Control\x07and\u00a0nbsp here."
    )
    validated = validate_pasted_text(sample, settings=settings)
    result = analyze_text_forensics(validated)

    assert result.whitespace_and_controls.control_char_count == 1
    assert result.whitespace_and_controls.line_ending_style == "MIXED"
    assert result.whitespace_and_controls.non_standard_space_count == 1
    assert result.structural_analysis.quote_style == "MIXED"
    assert result.structural_analysis.duplicate_line_count >= 2
    assert any(p.phrase == "the quick brown fox" for p in result.structural_analysis.repeated_phrases)


def test_timestamps_urls_script_and_language_honesty(settings: Settings) -> None:
    text = (
        "Posted 2026-11-18T17:48:00Z and 18 Nov 2026 at 17:55 EST. "
        "Reference link: https://example.org/report?id=42 and xn--e1afmkfd.xn--p1ai/test. "
        "<script>alert('xss')</script>"
    )
    validated = validate_pasted_text(text, settings=settings)
    result = analyze_text_forensics(validated)

    assert result.timestamp_extraction.total_matches >= 3
    assert all(m.provenance_status == "UNVERIFIED_TEXT_CLAIM" for m in result.timestamp_extraction.matches)

    assert result.url_domain_extraction.network_requests_performed is False
    assert "example.org" in result.url_domain_extraction.unique_domains
    assert any(u.is_punycode for u in result.url_domain_extraction.matches)

    # Language ID must honestly report UNAVAILABLE because no dedicated dependency is installed
    assert result.language_identification.status == "UNAVAILABLE"
    assert result.language_identification.detected_language is None
    assert len(result.unicode_analysis.script_distribution) >= 1

    # Literal <script> recorded passively as inert observation
    assert any("<script>" in msg for msg in result.structural_analysis.markup_or_code_patterns_detected)
    assert any("never executed" in d for d in result.disclosures)
    assert any("NOT prove authorship" in lim or "never constitute proof" in lim for lim in [*result.assessment.limitations, *result.disclosures])


# ---------------------------------------------------------------------------
# 3. API Endpoint, Authentication & Error Handling Tests
# ---------------------------------------------------------------------------


def test_analyze_text_endpoint_pasted_and_txt_upload(client: TestClient) -> None:
    payload_text = "Official log: Bus 14 departed Central Depot at 09:15 UTC."
    client_hash = hashlib.sha256(payload_text.encode("utf-8")).hexdigest()

    res_paste = client.post(
        "/api/v1/analyze/text",
        data={
            "text": payload_text,
            "client_sha256": client_hash,
            "source_label": "Transit Bulletin",
            "claimed_timestamp": "2026-11-18T09:15:00Z",
        },
    )
    assert res_paste.status_code == 200
    body = res_paste.json()
    assert body["success"] is True
    assert body["module"] == "text_forensics"
    assert body["provenance"]["input_mode"] == "pasted_text"
    assert body["provenance"]["hash_integrity_status"] == "VERIFIED"
    assert body["provenance"]["user_supplied_metadata"]["authenticated"] is False

    # TXT upload with BOM + client hash mismatch check
    raw_file = b"\xef\xbb\xbf" + payload_text.encode("utf-8")
    res_file = client.post(
        "/api/v1/analyze/text",
        files={"file": ("note.txt", raw_file, "text/plain")},
        data={"client_sha256": "0" * 64},
    )
    assert res_file.status_code == 200
    file_body = res_file.json()
    assert file_body["provenance"]["input_mode"] == "file_upload"
    assert file_body["provenance"]["encoding_detected"] == "utf-8-bom"
    assert file_body["provenance"]["bom_present"] is True
    assert file_body["provenance"]["hash_integrity_status"] == "MISMATCH"


def test_analyze_text_endpoint_rejects_missing_or_ambiguous_inputs(client: TestClient) -> None:
    res_empty = client.post("/api/v1/analyze/text", data={})
    assert res_empty.status_code == 400
    assert res_empty.json()["error"]["code"] == "empty_input"

    res_both = client.post(
        "/api/v1/analyze/text",
        files={"file": ("note.txt", b"hello", "text/plain")},
        data={"text": "hello"},
    )
    assert res_both.status_code == 400
    assert res_both.json()["error"]["code"] == "ambiguous_text_input"


def test_analyze_text_unauthenticated_and_invalid_token_rejected(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core import auth

    res_unauth = client.post(
        "/api/v1/analyze/text",
        headers={"Authorization": ""},
        data={"text": "Sample text"},
    )
    assert res_unauth.status_code == 401

    def reject_token(_token: str, _project_id: str) -> dict:
        raise auth.InvalidFirebaseToken("Firebase rejected the ID token.")

    monkeypatch.setattr(auth, "verify_firebase_id_token", reject_token)
    res_invalid = client.post(
        "/api/v1/analyze/text",
        headers={"Authorization": "Bearer tampered-token"},
        data={"text": "Sample text"},
    )
    assert res_invalid.status_code == 401


# ---------------------------------------------------------------------------
# 4. Cross-Modal Integration Honesty Tests
# ---------------------------------------------------------------------------


def test_cross_modal_text_integration_stays_inconclusive_without_invented_correlation(
    settings: Settings,
) -> None:
    validated = validate_pasted_text(
        "Claimed photo caption recorded on 2026-11-18T17:48:00Z.",
        settings=settings,
    )
    text_res: TextAnalyzeResponse = analyze_text_forensics(
        validated,
        claimed_timestamp="2026-11-18T17:48:00Z",
    )

    img_payload = {
        "success": True,
        "application": "TruthLens",
        "module": "image_forensics",
        "image_properties": {
            "filename": "photo.jpg",
            "format": "JPEG",
            "mime_type": "image/jpeg",
            "size_bytes": 1024,
            "size_readable": "1 KB",
            "width": 640,
            "height": 480,
            "aspect_ratio": 1.33,
            "pixel_count": 307200,
            "mode": "RGB",
            "has_transparency": False,
            "perceptual_hash": "a1b2c3d4e5f60718",
        },
        "sha256": "a" * 64,
        "analyses": [],
        "assessment": {"status": "COMPLETE", "summary": "OK", "limitations": []},
    }

    req = CrossModalCorrelateRequest(
        evidence_items=[
            EvidencePayloadItem(
                evidence_id="EV-TXT-1",
                media_type="text",
                file_name="caption.txt",
                sha256=text_res.provenance.original_bytes_sha256,
                analysis_id=text_res.analysis_id,
                text_analysis=text_res,
            ),
            EvidencePayloadItem(
                evidence_id="EV-IMG-1",
                media_type="image",
                file_name="photo.jpg",
                sha256="a" * 64,
                image_analysis=img_payload,
            ),
        ]
    )

    corr = run_cross_modal_correlation(req)
    assert corr.assessment.status == "INCONCLUSIVE"
    assert any("Text-to-image relationship" in obs and "INCONCLUSIVE" in obs for obs in corr.assessment.inconclusive_observations)

    text_timeline = [e for e in corr.chronological_timeline if e.evidence_id == "EV-TXT-1"][0]
    assert text_timeline.event_type == "text_note"
    assert text_timeline.timestamp_utc is None
    assert text_timeline.timezone_status == "MISSING"
