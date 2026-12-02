"""Deterministic Phase 6 Evidence Comparison service.

Reuses existing Phase 1-5 analysis payloads and Phase 4 cross-modal primitives
without re-decoding media or inventing unverified relationships.
"""

from __future__ import annotations

import difflib
import time
import unicodedata
import uuid
from typing import Any, Literal

from app.models.schemas import (
    AnalyzeResponse,
    AudioAnalyzeResponse,
    ComparisonIntegritySummary,
    ComparisonMetadataDiff,
    CrossModalCorrelateRequest,
    EvidenceCompareRequest,
    EvidenceCompareResponse,
    EvidencePayloadItem,
    TextAnalyzeResponse,
    VideoAnalyzeResponse,
)
from app.services.cross_modal import (
    hamming_distance,
    is_degenerate_hash,
    run_cross_modal_correlation,
)

TRUST_CANNOT_ESTABLISH = [
    "Hash equality establishes identical ingested byte sequences only; it does NOT establish common authorship, lawful origin, or absence of pre-ingest alteration.",
    "Perceptual dHash bit agreement measures structural luminance gradient similarity only; it is NOT a probability of authenticity or proof of visual identity.",
    "Metadata values (EXIF, container tags, user-supplied text labels/timestamps) are unauthenticated and can be modified, stripped, or fabricated.",
    "Structural, spectral, or pixel differences between two items do NOT prove manipulation or malicious tampering (benign re-encoding, cropping, or formatting changes can explain differences).",
    "This engine never produces speculative confidence percentages or binary verdicts of fabrication or authenticity.",
]


def _build_integrity_summary(item_a: EvidencePayloadItem, item_b: EvidencePayloadItem) -> ComparisonIntegritySummary:
    sha_a = item_a.sha256.lower()
    sha_b = item_b.sha256.lower()
    equal = sha_a == sha_b
    note = (
        "Both evidence items have identical SHA-256 digests (byte-for-byte identical at ingest). This does not prove authorship or unedited origin."
        if equal
        else "SHA-256 digests differ between the two evidence items. Byte differences may reflect different sources, re-encoding, cropping, metadata stripping, or edits."
    )
    return ComparisonIntegritySummary(
        sha256_a=sha_a,
        sha256_b=sha_b,
        sha256_equal=equal,
        integrity_note=note,
    )


def _compare_attr(attribute: str, val_a: Any, val_b: Any) -> ComparisonMetadataDiff:
    str_a = "Unavailable" if val_a is None or val_a == "" else str(val_a)
    str_b = "Unavailable" if val_b is None or val_b == "" else str(val_b)
    if str_a == "Unavailable" and str_b == "Unavailable":
        rel: Literal["MATCH", "DIFFERENT", "UNAVAILABLE"] = "UNAVAILABLE"
    elif str_a == str_b:
        rel = "MATCH"
    else:
        rel = "DIFFERENT"
    return ComparisonMetadataDiff(
        attribute=attribute,
        value_a=str_a,
        value_b=str_b,
        relation=rel,
    )


def _extract_image_metadata_fields(analysis: AnalyzeResponse) -> dict[str, Any]:
    for item in analysis.analyses:
        if item.name == "metadata" and item.details is not None:
            details = item.details
            return {
                "exif_present": getattr(details, "exif_present", None),
                "camera_make": getattr(details, "camera_make", None),
                "camera_model": getattr(details, "camera_model", None),
                "capture_datetime": getattr(details, "capture_datetime", None),
                "software": getattr(details, "software", None),
                "color_space": getattr(details, "color_space", None),
            }
    return {}


def compare_images(
    item_a: EvidencePayloadItem,
    item_b: EvidencePayloadItem,
) -> dict[str, Any]:
    """Compare two analyzed image items using SHA-256, dHash, geometry, and metadata."""
    img_a = item_a.image_analysis
    img_b = item_b.image_analysis
    assert img_a is not None and img_b is not None

    sha_equal = item_a.sha256.lower() == item_b.sha256.lower()
    props_a = img_a.image_properties
    props_b = img_b.image_properties

    hash_a = img_a.perceptual_hash or props_a.perceptual_hash
    hash_b = img_b.perceptual_hash or props_b.perceptual_hash

    dhash_distance: int | None = None
    bit_agreement: float | None = None
    dhash_status: str = "INCONCLUSIVE"
    if not hash_a or not hash_b or is_degenerate_hash(hash_a) or is_degenerate_hash(hash_b):
        dhash_status = "INCONCLUSIVE"
    else:
        dhash_distance = hamming_distance(hash_a, hash_b)
        bit_agreement = round(1.0 - (dhash_distance / 64.0), 4)
        if dhash_distance == 0:
            dhash_status = "EXACT_DHASH_MATCH"
        elif dhash_distance <= 8:
            dhash_status = "SIMILAR_GRADIENT"
        else:
            dhash_status = "DISSIMILAR"

    ar_a = round(props_a.width / max(1, props_a.height), 4)
    ar_b = round(props_b.width / max(1, props_b.height), 4)
    ar_delta = round(abs(ar_a - ar_b), 4)
    exact_dims = props_a.width == props_b.width and props_a.height == props_b.height

    meta_a = _extract_image_metadata_fields(img_a)
    meta_b = _extract_image_metadata_fields(img_b)

    rows = [
        _compare_attr("Format", props_a.format, props_b.format),
        _compare_attr("Dimensions (px)", f"{props_a.width}x{props_a.height}", f"{props_b.width}x{props_b.height}"),
        _compare_attr("Aspect Ratio", ar_a, ar_b),
        _compare_attr("File Size (bytes)", props_a.size_bytes, props_b.size_bytes),
        _compare_attr("Perceptual dHash (64-bit)", hash_a, hash_b),
        _compare_attr("EXIF Camera Make", meta_a.get("camera_make"), meta_b.get("camera_make")),
        _compare_attr("EXIF Camera Model", meta_a.get("camera_model"), meta_b.get("camera_model")),
        _compare_attr("EXIF Capture Datetime (unverified)", meta_a.get("capture_datetime"), meta_b.get("capture_datetime")),
        _compare_attr("EXIF Software Tag", meta_a.get("software"), meta_b.get("software")),
    ]

    observations: list[str] = []
    if sha_equal:
        observations.append("Images share the exact same SHA-256 digest (identical file bytes).")
    if dhash_status == "INCONCLUSIVE":
        observations.append(
            "Perceptual dHash comparison is INCONCLUSIVE: one or both hashes are missing or degenerate (low-texture / uniform frame)."
        )
    else:
        assert dhash_distance is not None and bit_agreement is not None
        observations.append(
            f"dHash Hamming distance is {dhash_distance}/64 bits ({bit_agreement * 100:.1f}% bit agreement, 64-bit structural luminance gradient check)."
        )

    if exact_dims:
        observations.append(f"Pixel dimensions match identically ({props_a.width}x{props_a.height}).")
    elif ar_delta <= 0.05:
        observations.append(
            f"Pixel dimensions differ ({props_a.width}x{props_a.height} vs {props_b.width}x{props_b.height}) while aspect ratios remain within 0.05."
        )
    else:
        observations.append(
            f"Aspect ratios diverge ({ar_a} vs {ar_b}), consistent with cropping, framing changes, or distinct captures."
        )

    diff_meta = [r.attribute for r in rows if r.attribute.startswith("EXIF") and r.relation == "DIFFERENT"]
    if diff_meta:
        observations.append(f"Metadata tags differ on: {', '.join(diff_meta)}.")

    if sha_equal and dhash_status == "EXACT_DHASH_MATCH":
        status = "MATCH_OBSERVED"
        summary = "Identical byte SHA-256 digests and matching perceptual dHash values observed."
    elif dhash_status == "INCONCLUSIVE" and not sha_equal:
        status = "INCONCLUSIVE"
        summary = "Byte digests differ and perceptual dHash comparison is inconclusive due to missing or degenerate hashes."
    elif dhash_status in {"EXACT_DHASH_MATCH", "SIMILAR_GRADIENT"}:
        status = "SIMILARITY_OBSERVED"
        summary = f"dHash bit agreement ({bit_agreement * 100:.1f}%) observed despite differing file bytes." if bit_agreement is not None else "Visual gradient similarity observed."
    else:
        status = "DIFFERENCES_OBSERVED"
        summary = "Byte digests and perceptual dHash structure differ between the two images."

    return {
        "status": status,
        "summary": summary,
        "rows": rows,
        "metrics": {
            "dhash_a": hash_a,
            "dhash_b": hash_b,
            "dhash_hamming_distance": dhash_distance,
            "dhash_bit_agreement": bit_agreement,
            "dhash_classification": dhash_status,
            "exact_dimensions_match": exact_dims,
            "aspect_ratio_delta": ar_delta,
        },
        "observations": observations,
        "establishes": [
            "Whether the two image files are bit-for-bit identical at ingest (SHA-256 equality).",
            "Structural 64-bit dHash gradient agreement, pixel dimensions, aspect ratios, and reported EXIF tag differences.",
        ],
        "methodology": [
            "SHA-256 exact byte comparison.",
            "64-bit dHash bitwise Hamming distance (skipping degenerate low-texture hashes as INCONCLUSIVE).",
            "Pixel geometry and parsed EXIF metadata tag comparison.",
        ],
        "limitations": [
            "dHash is sensitive to heavy cropping, rotation, mirroring, and extreme brightness shifts; low bit agreement does not rule out a derived crop.",
            "EXIF metadata tags can be altered or stripped without modifying pixel appearance.",
        ],
    }


def compare_videos(
    item_a: EvidencePayloadItem,
    item_b: EvidencePayloadItem,
) -> dict[str, Any]:
    """Compare two analyzed video items across properties, sampled frames, and temporal stats."""
    vid_a: VideoAnalyzeResponse | None = item_a.video_analysis
    vid_b: VideoAnalyzeResponse | None = item_b.video_analysis
    assert vid_a is not None and vid_b is not None

    sha_equal = item_a.sha256.lower() == item_b.sha256.lower()
    pa = vid_a.video_properties
    pb = vid_b.video_properties
    ta = vid_a.temporal_analysis
    tb = vid_b.temporal_analysis

    dur_delta = round(abs(pa.duration_seconds - pb.duration_seconds), 3)
    fps_delta = round(abs(pa.fps - pb.fps), 3)

    # Sampled-frame dHash comparison where non-degenerate frames are available
    valid_a = [f for f in (vid_a.sampled_frames or []) if not is_degenerate_hash(f.perceptual_hash)]
    valid_b = [f for f in (vid_b.sampled_frames or []) if not is_degenerate_hash(f.perceptual_hash)]

    min_frame_dist: int | None = None
    best_agreement: float | None = None
    best_pair: dict[str, Any] | None = None
    compatible_frames = bool(valid_a and valid_b)

    if compatible_frames:
        for fa in valid_a:
            for fb in valid_b:
                dist = hamming_distance(fa.perceptual_hash, fb.perceptual_hash)
                if min_frame_dist is None or dist < min_frame_dist:
                    min_frame_dist = dist
                    best_agreement = round(1.0 - (dist / 64.0), 4)
                    best_pair = {
                        "frame_a_index": fa.frame_index,
                        "frame_a_timestamp": fa.timestamp_formatted,
                        "frame_b_index": fb.frame_index,
                        "frame_b_timestamp": fb.timestamp_formatted,
                        "hamming_distance": dist,
                        "dhash_bit_agreement": best_agreement,
                    }

    rows = [
        _compare_attr("Container Format", pa.container_format, pb.container_format),
        _compare_attr("Video Codec", pa.video_codec, pb.video_codec),
        _compare_attr("Resolution", pa.resolution, pb.resolution),
        _compare_attr("Duration (s)", round(pa.duration_seconds, 3), round(pb.duration_seconds, 3)),
        _compare_attr("Frame Rate (fps)", round(pa.fps, 3), round(pb.fps, 3)),
        _compare_attr("Audio Stream Present", pa.has_audio, pb.has_audio),
        _compare_attr("Scene Cuts Detected", ta.scene_cuts_detected, tb.scene_cuts_detected),
        _compare_attr("Frozen Intervals", ta.frozen_intervals_detected, tb.frozen_intervals_detected),
        _compare_attr("Sampled Frames Evaluated", len(vid_a.sampled_frames), len(vid_b.sampled_frames)),
    ]

    observations = [
        f"Container durations differ by {dur_delta:.3f}s ({pa.duration_seconds:.2f}s vs {pb.duration_seconds:.2f}s); frame rates differ by {fps_delta:.3f} fps."
    ]
    if compatible_frames and best_agreement is not None and min_frame_dist is not None and best_pair is not None:
        observations.append(
            f"Best sampled-frame dHash agreement: {best_agreement * 100:.1f}% ({min_frame_dist}/64 Hamming distance between Video A frame #{best_pair['frame_a_index']} and Video B frame #{best_pair['frame_b_index']})."
        )
    else:
        observations.append(
            "Sampled-frame dHash comparison is INCONCLUSIVE: non-degenerate sampled frame hashes were unavailable in one or both videos."
        )

    if sha_equal:
        status = "MATCH_OBSERVED"
        summary = "Both videos share an identical SHA-256 digest and container properties."
    elif not compatible_frames and not sha_equal:
        status = "DIFFERENCES_OBSERVED" if (dur_delta > 0 or pa.resolution != pb.resolution or pa.video_codec != pb.video_codec) else "INCONCLUSIVE"
        summary = "Video files differ at byte/stream level; sampled-frame hash comparison was inconclusive."
    elif best_agreement is not None and min_frame_dist is not None and min_frame_dist <= 8:
        status = "SIMILARITY_OBSERVED"
        summary = f"Distinct video files exhibit sampled-frame dHash alignment ({best_agreement * 100:.1f}% bit agreement on closest sampled pair)."
    else:
        status = "DIFFERENCES_OBSERVED"
        summary = "Videos differ in stream properties and/or sampled-frame perceptual hashes."

    return {
        "status": status,
        "summary": summary,
        "rows": rows,
        "metrics": {
            "duration_delta_seconds": dur_delta,
            "fps_delta": fps_delta,
            "resolution_match": pa.resolution == pb.resolution,
            "codec_match": pa.video_codec == pb.video_codec,
            "compatible_for_frame_comparison": compatible_frames,
            "closest_sampled_frame_pair": best_pair,
            "scene_cuts_a": ta.scene_cuts_detected,
            "scene_cuts_b": tb.scene_cuts_detected,
        },
        "observations": observations,
        "establishes": [
            "Container/stream parameter differences (codec, resolution, duration, fps) and SHA-256 equality.",
            "dHash bit agreement across sampled frames only, plus temporal scene-cut/freeze summary differences.",
        ],
        "methodology": [
            "Container and stream property delta calculation.",
            "Pairwise 64-bit dHash Hamming distance across non-degenerate sampled frames.",
            "Temporal transition summary comparison.",
        ],
        "limitations": [
            "Only sparsely sampled frames are represented in VideoAnalyzeResponse; unsampled frames between sample timestamps are NOT compared.",
            "Time-offset, speed changes, or heavy recompression can reduce sampled-frame alignment even between derived clips.",
        ],
    }


def compare_audios(
    item_a: EvidencePayloadItem,
    item_b: EvidencePayloadItem,
) -> dict[str, Any]:
    """Compare two analyzed audio items across stream specs, waveform/FFT metrics, and temporal counts."""
    aud_a: AudioAnalyzeResponse | None = item_a.audio_analysis
    aud_b: AudioAnalyzeResponse | None = item_b.audio_analysis
    assert aud_a is not None and aud_b is not None

    sha_equal = item_a.sha256.lower() == item_b.sha256.lower()
    pa, pb = aud_a.audio_properties, aud_b.audio_properties
    wa, wb = aud_a.waveform_analysis, aud_b.waveform_analysis
    fa, fb = aud_a.frequency_analysis, aud_b.frequency_analysis
    ta, tb = aud_a.temporal_analysis, aud_b.temporal_analysis
    qa, qb = aud_a.quality_indicators, aud_b.quality_indicators

    dur_delta = round(abs(pa.duration_seconds - pb.duration_seconds), 3)
    rms_delta = round(abs(wa.rms_dbfs - wb.rms_dbfs), 2)
    peak_delta = round(abs(wa.peak_dbfs - wb.peak_dbfs), 2)
    centroid_delta = round(abs(fa.spectral_centroid_hz - fb.spectral_centroid_hz), 2)
    noise_floor_delta = round(abs(qa.noise_floor_dbfs - qb.noise_floor_dbfs), 2)

    bands_a = {b.band_name: b.energy_percentage for b in fa.frequency_bands}
    bands_b = {b.band_name: b.energy_percentage for b in fb.frequency_bands}
    band_deltas = {
        band: round(abs(bands_a[band] - bands_b[band]), 2)
        for band in bands_a
        if band in bands_b
    }

    rows = [
        _compare_attr("Format / Codec", f"{pa.format} ({pa.codec})", f"{pb.format} ({pb.codec})"),
        _compare_attr("Duration (s)", round(pa.duration_seconds, 3), round(pb.duration_seconds, 3)),
        _compare_attr("Sample Rate (Hz)", pa.sample_rate, pb.sample_rate),
        _compare_attr("Channels", f"{pa.channels} ({pa.channel_layout})", f"{pb.channels} ({pb.channel_layout})"),
        _compare_attr("Peak / RMS Level (dBFS)", f"{wa.peak_dbfs} / {wa.rms_dbfs}", f"{wb.peak_dbfs} / {wb.rms_dbfs}"),
        _compare_attr("Dynamic Range (dB)", wa.dynamic_range_db, wb.dynamic_range_db),
        _compare_attr("Spectral Centroid (Hz)", fa.spectral_centroid_hz, fb.spectral_centroid_hz),
        _compare_attr("Noise Floor (dBFS)", qa.noise_floor_dbfs, qb.noise_floor_dbfs),
        _compare_attr("Amplitude Spikes", ta.amplitude_spikes_detected, tb.amplitude_spikes_detected),
        _compare_attr("Distortion Risk", qa.distortion_risk, qb.distortion_risk),
    ]

    observations = [
        f"Duration delta: {dur_delta:.3f}s; sample rate: {pa.sample_rate} Hz vs {pb.sample_rate} Hz; channels: {pa.channels} vs {pb.channels}.",
        f"RMS level delta: {rms_delta:.2f} dB; spectral centroid delta: {centroid_delta:.2f} Hz; noise floor delta: {noise_floor_delta:.2f} dB.",
    ]
    if qa.estimated_high_frequency_cutoff_hz != qb.estimated_high_frequency_cutoff_hz:
        observations.append(
            f"Estimated high-frequency cutoffs differ ({qa.estimated_high_frequency_cutoff_hz} Hz vs {qb.estimated_high_frequency_cutoff_hz} Hz)."
        )

    if sha_equal:
        status = "MATCH_OBSERVED"
        summary = "Both audio items share an identical SHA-256 digest and stream parameters."
    elif dur_delta <= 0.1 and pa.sample_rate == pb.sample_rate and centroid_delta <= 50.0 and rms_delta <= 3.0:
        status = "SIMILARITY_OBSERVED"
        summary = "Audio tracks differ in SHA-256 bytes but exhibit close stream duration and aggregate acoustic/spectral metrics."
    else:
        status = "DIFFERENCES_OBSERVED"
        summary = "Audio items differ across container/stream specifications or measured waveform/spectral properties."

    return {
        "status": status,
        "summary": summary,
        "rows": rows,
        "metrics": {
            "duration_delta_seconds": dur_delta,
            "sample_rate_match": pa.sample_rate == pb.sample_rate,
            "channels_match": pa.channels == pb.channels,
            "rms_dbfs_delta": rms_delta,
            "peak_dbfs_delta": peak_delta,
            "spectral_centroid_delta_hz": centroid_delta,
            "noise_floor_delta_db": noise_floor_delta,
            "band_energy_percentage_deltas": band_deltas,
        },
        "observations": observations,
        "establishes": [
            "Container/codec parameters, sample-rate/channel compatibility, and measured waveform/spectral summary differences.",
        ],
        "methodology": [
            "Stream metadata and SHA-256 equality check.",
            "Differential comparison of 32-bit float waveform statistics, 7-band FFT spectral centroid/rolloff, and temporal spike counts.",
        ],
        "limitations": [
            "Aggregate spectral and RMS metrics do NOT verify speaker identity, acoustic authenticity, or whether two recordings share a physical source.",
            "Lossy transcoding or gain normalization alters waveform and high-frequency energy without indicating tampering.",
        ],
    }


def compare_texts(
    item_a: EvidencePayloadItem,
    item_b: EvidencePayloadItem,
    text_a: str | None,
    text_b: str | None,
) -> dict[str, Any]:
    """Compare two analyzed text evidence items across raw bytes, NFC form, Unicode, formatting, and structure."""
    ta: TextAnalyzeResponse | None = item_a.text_analysis
    tb: TextAnalyzeResponse | None = item_b.text_analysis
    assert ta is not None and tb is not None

    sha_equal = ta.provenance.original_bytes_sha256.lower() == tb.provenance.original_bytes_sha256.lower()
    nfc_sha_equal = (
        ta.provenance.normalized_representation_sha256.lower()
        == tb.provenance.normalized_representation_sha256.lower()
    )

    exact_text_match: bool | None = None
    nfc_text_match: bool | None = nfc_sha_equal
    lexical_similarity_ratio: float | None = None
    diff_hunks: list[str] = []

    if text_a is not None and text_b is not None:
        exact_text_match = text_a == text_b
        nfc_a = unicodedata.normalize("NFC", text_a)
        nfc_b = unicodedata.normalize("NFC", text_b)
        nfc_text_match = nfc_a == nfc_b
        matcher = difflib.SequenceMatcher(None, nfc_a, nfc_b)
        lexical_similarity_ratio = round(matcher.ratio(), 4)
        raw_diff = list(
            difflib.unified_diff(
                nfc_a.splitlines(),
                nfc_b.splitlines(),
                fromfile=item_a.file_name,
                tofile=item_b.file_name,
                lineterm="",
                n=1,
            )
        )
        diff_hunks = raw_diff[:40]

    phrases_a = {p.phrase for p in ta.structural_analysis.repeated_phrases}
    phrases_b = {p.phrase for p in tb.structural_analysis.repeated_phrases}
    shared_phrases = sorted(phrases_a & phrases_b)

    rows = [
        _compare_attr("Encoding / BOM", ta.provenance.encoding_detected, tb.provenance.encoding_detected),
        _compare_attr("Normalized (NFC) SHA-256", ta.provenance.normalized_representation_sha256[:16] + "...", tb.provenance.normalized_representation_sha256[:16] + "..."),
        _compare_attr("Characters / Words", f"{ta.statistics.character_count} / {ta.statistics.word_count}", f"{tb.statistics.character_count} / {tb.statistics.word_count}"),
        _compare_attr("NFC Canonical", ta.unicode_analysis.is_nfc_normalized, tb.unicode_analysis.is_nfc_normalized),
        _compare_attr("Invisible / Format Chars", ta.unicode_analysis.invisible_char_count, tb.unicode_analysis.invisible_char_count),
        _compare_attr("BiDi Controls", ta.unicode_analysis.bidi_control_count, tb.unicode_analysis.bidi_control_count),
        _compare_attr("Mixed-Script Tokens", ta.unicode_analysis.mixed_script_token_count, tb.unicode_analysis.mixed_script_token_count),
        _compare_attr("Line Ending Style", ta.whitespace_and_controls.line_ending_style, tb.whitespace_and_controls.line_ending_style),
        _compare_attr("Control Characters (Cc)", ta.whitespace_and_controls.control_char_count, tb.whitespace_and_controls.control_char_count),
        _compare_attr("Quote / Dash Style", f"{ta.structural_analysis.quote_style} / {ta.structural_analysis.dash_style}", f"{tb.structural_analysis.quote_style} / {tb.structural_analysis.dash_style}"),
    ]

    observations: list[str] = []
    if sha_equal:
        observations.append("Exact original-byte SHA-256 match: both text items contain identical UTF-8 bytes.")
    elif nfc_sha_equal:
        observations.append(
            "Original bytes differ (e.g., BOM or non-NFC Unicode decomposition), while NFC-normalized representations have matching SHA-256 digests."
        )
    else:
        observations.append("Both original-byte and NFC-normalized representations differ between Text A and Text B.")

    if ta.unicode_analysis.total_suspicious_findings != tb.unicode_analysis.total_suspicious_findings:
        observations.append(
            f"Suspicious Unicode finding counts differ ({ta.unicode_analysis.total_suspicious_findings} vs {tb.unicode_analysis.total_suspicious_findings})."
        )
    if ta.whitespace_and_controls.line_ending_style != tb.whitespace_and_controls.line_ending_style:
        observations.append(
            f"Line-ending conventions differ ({ta.whitespace_and_controls.line_ending_style} vs {tb.whitespace_and_controls.line_ending_style})."
        )
    if shared_phrases:
        observations.append(f"Shared repeated n-gram phrases: {', '.join(shared_phrases[:5])}.")

    if sha_equal:
        status = "MATCH_OBSERVED"
        summary = "Both text evidence items are byte-for-byte identical."
    elif nfc_sha_equal:
        status = "SIMILARITY_OBSERVED"
        summary = "Raw byte encodings differ, but canonical NFC-normalized text matches identically."
    else:
        status = "DIFFERENCES_OBSERVED"
        summary = "Text evidence items differ in normalized content, Unicode composition, or formatting."

    return {
        "status": status,
        "summary": summary,
        "rows": rows,
        "metrics": {
            "exact_bytes_match": sha_equal,
            "nfc_normalized_hash_match": nfc_sha_equal,
            "exact_text_match": exact_text_match,
            "nfc_text_match": nfc_text_match,
            "lexical_sequence_ratio": lexical_similarity_ratio,
            "diff_hunks": diff_hunks,
            "shared_repeated_phrases": shared_phrases,
            "unicode_delta": {
                "invisible_a": ta.unicode_analysis.invisible_char_count,
                "invisible_b": tb.unicode_analysis.invisible_char_count,
                "bidi_a": ta.unicode_analysis.bidi_control_count,
                "bidi_b": tb.unicode_analysis.bidi_control_count,
                "mixed_script_a": ta.unicode_analysis.mixed_script_token_count,
                "mixed_script_b": tb.unicode_analysis.mixed_script_token_count,
            },
        },
        "observations": observations,
        "establishes": [
            "Whether raw UTF-8 bytes and NFC-normalized Unicode representations match.",
            "Exact differences in invisible/BiDi/control codepoints, whitespace, line endings, and repeated phrase patterns.",
        ],
        "methodology": [
            "Raw-byte SHA-256 vs NFC-normalized SHA-256 comparison.",
            "Unicode canonicalization comparison and bounded line-level difflib inspection.",
            "Control-character, line-ending, quote/dash, and repeated n-gram comparison.",
        ],
        "limitations": [
            "Textual similarity or shared repeated phrases do NOT establish common authorship, copying direction, or fabrication.",
            "When raw text bodies are withheld from the comparison request, line-level diff hunks are unavailable.",
        ],
    }


def compare_evidence_items(request: EvidenceCompareRequest) -> EvidenceCompareResponse:
    """Compare two analyzed evidence items across same-modality or defensible cross-modal methods."""
    start = time.perf_counter()
    item_a = request.evidence_a
    item_b = request.evidence_b
    integrity = _build_integrity_summary(item_a, item_b)

    same_type = item_a.media_type == item_b.media_type
    cross_modal_result = None

    if same_type and item_a.media_type == "image":
        kind: Literal["IMAGE_IMAGE", "VIDEO_VIDEO", "AUDIO_AUDIO", "TEXT_TEXT", "CROSS_MODAL"] = "IMAGE_IMAGE"
        outcome = compare_images(item_a, item_b)
    elif same_type and item_a.media_type == "video":
        kind = "VIDEO_VIDEO"
        outcome = compare_videos(item_a, item_b)
    elif same_type and item_a.media_type == "audio":
        kind = "AUDIO_AUDIO"
        outcome = compare_audios(item_a, item_b)
    elif same_type and item_a.media_type == "text":
        kind = "TEXT_TEXT"
        outcome = compare_texts(item_a, item_b, request.text_content_a, request.text_content_b)
    else:
        kind = "CROSS_MODAL"
        cross_modal_result = run_cross_modal_correlation(
            CrossModalCorrelateRequest(
                investigation_id=request.investigation_id,
                evidence_items=[item_a, item_b],
                time_sync_tolerance_ms=request.time_sync_tolerance_ms,
            )
        )
        cm_assess = cross_modal_result.assessment
        has_inconclusive = cm_assess.status == "INCONCLUSIVE"
        if has_inconclusive:
            status: Literal["MATCH_OBSERVED", "SIMILARITY_OBSERVED", "DIFFERENCES_OBSERVED", "INCONCLUSIVE"] = "INCONCLUSIVE"
        elif cm_assess.conflicting_observations:
            status = "DIFFERENCES_OBSERVED"
        elif cm_assess.supporting_observations:
            status = "SIMILARITY_OBSERVED"
        else:
            status = "INCONCLUSIVE"

        outcome = {
            "status": status,
            "summary": cm_assess.executive_summary,
            "rows": [
                _compare_attr("Modality", item_a.media_type.upper(), item_b.media_type.upper()),
                _compare_attr("File Size / Descriptor", item_a.file_name, item_b.file_name),
            ],
            "metrics": {
                "cross_modal_status": cm_assess.status,
                "supporting_count": len(cm_assess.supporting_observations),
                "conflicting_count": len(cm_assess.conflicting_observations),
                "inconclusive_count": len(cm_assess.inconclusive_observations),
            },
            "observations": [
                *cm_assess.supporting_observations,
                *cm_assess.conflicting_observations,
                *cm_assess.inconclusive_observations,
            ],
            "establishes": [
                "Only relationships explicitly supported by the Phase 4 cross-modal engine (Image-to-Video sampled dHash, authenticated Video-to-Audio sync, and Image-to-Audio metadata window).",
            ],
            "methodology": [
                "Delegated directly to Phase 4 run_cross_modal_correlation without inventing unsupported cross-modal metrics.",
            ],
            "limitations": cm_assess.overall_limitations,
        }

    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
    return EvidenceCompareResponse(
        comparison_id=f"cmp_{uuid.uuid4().hex[:12]}",
        investigation_id=request.investigation_id,
        comparison_kind=kind,
        status=outcome["status"],
        summary=outcome["summary"],
        evidence_a_id=item_a.evidence_id,
        evidence_b_id=item_b.evidence_id,
        evidence_a_filename=item_a.file_name,
        evidence_b_filename=item_b.file_name,
        media_type_a=item_a.media_type,
        media_type_b=item_b.media_type,
        integrity=integrity,
        attribute_rows=outcome["rows"],
        metrics=outcome["metrics"],
        observations=outcome["observations"],
        what_it_establishes=outcome["establishes"],
        what_it_cannot_establish=TRUST_CANNOT_ESTABLISH,
        methodology=outcome["methodology"],
        limitations=outcome["limitations"],
        cross_modal_result=cross_modal_result,
        processing_duration_ms=elapsed_ms,
    )
