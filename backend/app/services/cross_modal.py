"""Cross-modal forensic correlation engine for TruthLens (Phase 4).

Synthesizes observations across image, video, and audio forensic outputs:
- Image <-> Video: 64-bit dHash perceptual frame matching and dimension comparison.
- Video <-> Audio: Timeline alignment of video scene cuts with audio amplitude spikes.
- Image <-> Audio: Strictly restricted to container metadata, timestamps, and case context.
- Unified Chronology: UTC/local timezone preservation, event intervals, and source attribution.
- Unified Synthesis: Supporting, conflicting, and inconclusive observations without arbitrary scores.
"""

from __future__ import annotations

import datetime
import logging
import re
import time
import uuid
from typing import Any, Literal

import numpy as np
from PIL import Image

from app.models.schemas import (
    ChronologicalEvent,
    CrossModalCorrelateRequest,
    CrossModalCorrelateResponse,
    EventAlignmentPair,
    EvidencePayloadItem,
    ImageAudioCorrelation,
    ImageVideoCorrelation,
    UnifiedAssessment,
    VideoAudioCorrelation,
)

logger = logging.getLogger(__name__)

# Standard trust disclosure for unverified client-submitted forensic payloads
CROSS_MODAL_DISCLOSURES = [
    "Cross-modal correlation processes client-submitted forensic analysis data and does not independently re-authenticate raw original files on ingest.",
    "Perceptual hash agreement (dHash bit agreement) between an image and a video frame measures structural luminance gradient consistency; it is not a probability of authenticity, nor proof of visual identity or unedited capture.",
    "Unsampled video frames are not evaluated during frame-level perceptual comparison.",
    "Temporal alignment between video cuts and audio transients is an analytical parameter comparison (default tolerance 150 ms) and does not inherently prove synchronization, editing, or tampering.",
    "Container stream duration difference is an encoding/container property and is evaluated independently from event-level synchronization verification.",
    "Static visual pixels cannot be mapped to acoustic frequencies. Image-to-audio correlation is strictly confined to recorded container timestamps and provenance metadata.",
    "Cross-modal correlation operates on submitted evidence descriptors. Client-supplied hashes and locally recorded custody entries are not independently re-verified or server-attested during cross-modal correlation, and do not constitute formal ISO/IEC 27037 legal chain of custody.",
]


def compute_dhash(image: Image.Image) -> str:
    """Compute an 8x8 difference hash (dHash) as a 16-character hexadecimal string.

    Uses a 9x8 grayscale downsampling comparing adjacent row pixels to yield 64 bits.
    """
    resized = image.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    pixels = np.asarray(resized, dtype=np.int32)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bit_string = "".join("1" if b else "0" for b in diff.flatten())
    hash_val = int(bit_string, 2)
    return f"{hash_val:016x}"


def compute_image_dhash_from_bytes(data: bytes) -> str | None:
    """Safely decode raw image bytes and compute its 64-bit dHash."""
    try:
        from io import BytesIO

        with Image.open(BytesIO(data)) as img:
            return compute_dhash(img)
    except Exception as exc:
        logger.debug("Failed to compute dHash from raw bytes: %s", exc)
        return None


def hamming_distance(hex1: str, hex2: str) -> int:
    """Compute bitwise Hamming distance between two 16-character hexadecimal hashes."""
    try:
        val1 = int(hex1, 16)
        val2 = int(hex2, 16)
        return bin(val1 ^ val2).count("1")
    except (ValueError, TypeError):
        return 64


def is_degenerate_hash(hex_hash: str | None) -> bool:
    """Detect flat, solid-color, or low-texture degenerate hashes (all 0s or all 1s)."""
    if not hex_hash or len(hex_hash) != 16:
        return True
    try:
        val = int(hex_hash, 16)
        if val == 0 or val == (1 << 64) - 1:
            return True
        # Check for repetitive identical row byte patterns
        raw_bytes = val.to_bytes(8, byteorder="big")
        if all(b == raw_bytes[0] for b in raw_bytes) and (raw_bytes[0] in (0x00, 0xFF)):
            return True
        return False
    except ValueError:
        return True


def parse_timestamp_safe(ts_str: str | None) -> tuple[datetime.datetime | None, str]:
    """Parse various datetime representations into a datetime object and timezone status.

    Returns:
        (datetime_obj, timezone_status)
        timezone_status is one of: "UTC_VERIFIED", "TIMEZONE_PRESERVED", "UNKNOWN_TIMEZONE", "MISSING"
    """
    if not ts_str or not isinstance(ts_str, str) or not ts_str.strip():
        return None, "MISSING"

    cleaned = ts_str.strip()

    # Standard ISO 8601 with Z
    if cleaned.endswith("Z"):
        try:
            dt = datetime.datetime.fromisoformat(cleaned[:-1] + "+00:00")
            return dt, "UTC_VERIFIED"
        except ValueError:
            pass

    # ISO with explicit offset (+HH:MM or -HH:MM)
    if re.search(r"[+-]\d{2}:\d{2}$", cleaned):
        try:
            dt = datetime.datetime.fromisoformat(cleaned)
            return dt, "TIMEZONE_PRESERVED"
        except ValueError:
            pass

    # EXIF format: "YYYY:MM:DD HH:MM:SS"
    if re.match(r"^\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}", cleaned):
        try:
            parts = cleaned.split(" ", 1)
            date_part = parts[0].replace(":", "-")
            dt = datetime.datetime.fromisoformat(f"{date_part}T{parts[1]}")
            return dt, "UNKNOWN_TIMEZONE"
        except ValueError:
            pass

    # Generic ISO without offset: "YYYY-MM-DDTHH:MM:SS" or "YYYY-MM-DD HH:MM:SS"
    try:
        dt = datetime.datetime.fromisoformat(cleaned.replace(" ", "T"))
        if dt.tzinfo is not None:
            return dt, "TIMEZONE_PRESERVED"
        return dt, "UNKNOWN_TIMEZONE"
    except ValueError:
        pass

    return None, "MISSING"


def correlate_image_to_video(
    image_ev: EvidencePayloadItem,
    video_ev: EvidencePayloadItem,
) -> ImageVideoCorrelation:
    """Compare an image against sampled video frames using 64-bit dHash."""
    img_analysis = image_ev.image_analysis
    vid_analysis = video_ev.video_analysis

    if not img_analysis or not vid_analysis:
        return ImageVideoCorrelation(
            image_evidence_id=image_ev.evidence_id,
            video_evidence_id=video_ev.evidence_id,
            image_filename=image_ev.file_name,
            video_filename=video_ev.file_name,
            hamming_distance=64,
            visual_similarity_score=0.0,
            match_classification="INCONCLUSIVE",
            observations=["Missing analysis payload for image or video."],
            limitations=["Analysis results incomplete for correlation."],
        )

    # Resolve image perceptual hash
    img_hash = (
        img_analysis.perceptual_hash
        or img_analysis.image_properties.perceptual_hash
    )

    sampled_frames = vid_analysis.sampled_frames or []

    # Handle degenerate or missing hash conditions
    if not img_hash or is_degenerate_hash(img_hash):
        return ImageVideoCorrelation(
            image_evidence_id=image_ev.evidence_id,
            video_evidence_id=video_ev.evidence_id,
            image_filename=image_ev.file_name,
            video_filename=video_ev.file_name,
            image_perceptual_hash=img_hash,
            hamming_distance=64,
            visual_similarity_score=0.0,
            match_classification="INCONCLUSIVE",
            observations=[
                "Image perceptual hash is missing or represents a low-texture degenerate visual region."
            ],
            limitations=[
                "Perceptual dHash cannot reliably evaluate flat solid-color images or images without texture."
            ],
        )

    if not sampled_frames:
        return ImageVideoCorrelation(
            image_evidence_id=image_ev.evidence_id,
            video_evidence_id=video_ev.evidence_id,
            image_filename=image_ev.file_name,
            video_filename=video_ev.file_name,
            image_perceptual_hash=img_hash,
            hamming_distance=64,
            visual_similarity_score=0.0,
            match_classification="INCONCLUSIVE",
            observations=["Video contains no sampled frames for visual comparison."],
            limitations=["Unsampled video frames cannot be evaluated."],
        )

    # Compute distances to all sampled frames
    distances: list[tuple[int, int, str, float]] = []  # (dist, frame_index, timestamp_formatted, timestamp_seconds)
    for frame in sampled_frames:
        f_hash = frame.perceptual_hash
        dist = hamming_distance(img_hash, f_hash)
        distances.append((dist, frame.frame_index, frame.timestamp_formatted, frame.timestamp_seconds))

    distances.sort(key=lambda x: x[0])
    min_dist = distances[0][0]
    best_match = distances[0]

    # Find all candidate frames that tie for min distance
    candidate_indices = [d[1] for d in distances if d[0] == min_dist]

    # Normalized score: 1.0 - (dist / 64)
    sim_score = max(0.0, round(1.0 - (min_dist / 64.0), 4))

    # Classification
    if min_dist == 0:
        classification = "EXACT_HASH_MATCH"
    elif min_dist <= 8:
        classification = "SIMILARITY_CANDIDATE"
    else:
        classification = "DISSIMILAR"

    # Compare dimensions
    img_props = img_analysis.image_properties
    vid_props = vid_analysis.video_properties

    img_ar = round(img_props.width / max(1, img_props.height), 3)
    vid_ar = round(vid_props.width / max(1, vid_props.height), 3)
    ar_match = abs(img_ar - vid_ar) <= 0.05

    dim_comp = {
        "image_dimensions": f"{img_props.width}x{img_props.height}",
        "video_dimensions": f"{vid_props.width}x{vid_props.height}",
        "image_aspect_ratio": img_ar,
        "video_aspect_ratio": vid_ar,
        "aspect_ratios_match": ar_match,
        "exact_resolution_match": (
            img_props.width == vid_props.width and img_props.height == vid_props.height
        ),
    }

    # Compare timestamps if available
    img_exif_ts: str | None = None
    for item in img_analysis.analyses:
        if item.name == "metadata" and item.details and hasattr(item.details, "capture_datetime"):
            img_exif_ts = item.details.capture_datetime
            break

    vid_container_ts = vid_props.tags.get("creation_time") or vid_props.tags.get("date")

    ts_comp: dict[str, Any] = {
        "image_capture_timestamp": img_exif_ts,
        "video_container_timestamp": vid_container_ts,
    }

    observations: list[str] = []
    if classification == "EXACT_HASH_MATCH":
        observations.append(
            f"Image has an exact perceptual dHash match (0 bit distance) with video frame #{best_match[1]} at {best_match[2]}."
        )
    elif classification == "SIMILARITY_CANDIDATE":
        observations.append(
            f"Image exhibits {sim_score * 100:.1f}% dHash bit agreement ({64 - min_dist}/64 matching bits) "
            f"with video frame #{best_match[1]} at {best_match[2]}."
        )
    else:
        observations.append(
            f"Image has low dHash bit agreement with all {len(sampled_frames)} sampled video frames "
            f"(closest Hamming distance: {min_dist}/64 bits, {sim_score * 100:.1f}% bit agreement)."
        )

    if len(candidate_indices) > 1:
        observations.append(
            f"{len(candidate_indices)} sampled frames share the identical closest Hamming distance ({min_dist} bits)."
        )

    if dim_comp["exact_resolution_match"]:
        observations.append("Image resolution exactly matches the native video stream resolution.")
    elif ar_match:
        observations.append("Image and video aspect ratios are consistent, though pixel dimensions differ.")
    else:
        observations.append(
            f"Aspect ratios diverge (Image: {img_ar}:1, Video: {vid_ar}:1), indicating cropping or different sensor ratios."
        )

    limitations = [
        f"Only {len(sampled_frames)} sampled video frames were evaluated out of {vid_props.frame_count} total frames; unsampled frames are unevaluated.",
        "Perceptual dHash bit agreement measures structural luminance gradient consistency between downsampled frames. It is NOT a probability of authenticity, nor proof of visual identity or unedited capture.",
    ]

    return ImageVideoCorrelation(
        image_evidence_id=image_ev.evidence_id,
        video_evidence_id=video_ev.evidence_id,
        image_filename=image_ev.file_name,
        video_filename=video_ev.file_name,
        image_perceptual_hash=img_hash,
        closest_frame_index=best_match[1],
        closest_frame_timestamp=best_match[2],
        closest_frame_timestamp_seconds=round(best_match[3], 3),
        candidate_frame_indices=candidate_indices,
        hamming_distance=min_dist,
        visual_similarity_score=sim_score,
        match_classification=classification,
        dimension_comparison=dim_comp,
        timestamp_comparison=ts_comp,
        metadata_comparison={},
        observations=observations,
        limitations=limitations,
    )


def align_video_and_audio_events(
    video_cuts: list[tuple[float, str]],
    audio_spikes: list[tuple[float, str]],
    tolerance_ms: float = 150.0,
) -> tuple[list[EventAlignmentPair], list[float], list[float], float]:
    """Greedy 1-to-1 event alignment algorithm for co-occurring video cuts and audio spikes within tolerance."""
    tau_sec = tolerance_ms / 1000.0
    candidate_pairs: list[tuple[float, int, int]] = []  # (delta_sec, cut_idx, spike_idx)
    for c_idx, (c_sec, _) in enumerate(video_cuts):
        for s_idx, (s_sec, _) in enumerate(audio_spikes):
            delta = abs(c_sec - s_sec)
            if delta <= tau_sec:
                candidate_pairs.append((delta, c_idx, s_idx))

    # Sort candidates by smallest delta
    candidate_pairs.sort(key=lambda x: x[0])

    matched_cuts: set[int] = set()
    matched_spikes: set[int] = set()
    matched_pairs: list[EventAlignmentPair] = []

    for delta, c_idx, s_idx in candidate_pairs:
        if c_idx not in matched_cuts and s_idx not in matched_spikes:
            matched_cuts.add(c_idx)
            matched_spikes.add(s_idx)
            matched_pairs.append(
                EventAlignmentPair(
                    video_cut_timestamp_seconds=video_cuts[c_idx][0],
                    audio_spike_timestamp_seconds=audio_spikes[s_idx][0],
                    time_delta_ms=round(delta * 1000.0, 1),
                    video_timestamp_formatted=video_cuts[c_idx][1],
                    audio_timestamp_formatted=audio_spikes[s_idx][1],
                )
            )

    unmatched_cuts = [video_cuts[i][0] for i in range(len(video_cuts)) if i not in matched_cuts]
    unmatched_spikes = [audio_spikes[i][0] for i in range(len(audio_spikes)) if i not in matched_spikes]

    sync_ratio = (
        round(len(matched_pairs) / max(1, len(video_cuts)), 3)
        if len(video_cuts) > 0
        else 0.0
    )
    return matched_pairs, unmatched_cuts, unmatched_spikes, sync_ratio


def correlate_video_to_audio(
    video_ev: EvidencePayloadItem,
    audio_ev: EvidencePayloadItem,
    tolerance_ms: float = 150.0,
) -> VideoAudioCorrelation:
    """Compare video scene-cut transitions against audio amplitude spikes."""
    vid_analysis = video_ev.video_analysis
    aud_analysis = audio_ev.audio_analysis

    if not vid_analysis or not aud_analysis:
        return VideoAudioCorrelation(
            video_evidence_id=video_ev.evidence_id,
            audio_evidence_id=audio_ev.evidence_id,
            video_filename=video_ev.file_name,
            audio_filename=audio_ev.file_name,
            is_embedded_track=False,
            has_shared_time_origin=False,
            tolerance_ms=tolerance_ms,
            total_video_scene_cuts=0,
            total_audio_spikes=0,
            matched_events_count=0,
            unmatched_video_cuts_count=0,
            unmatched_audio_spikes_count=0,
            synchronization_ratio=0.0,
            correlation_status="INCONCLUSIVE",
            observations=["Missing analysis payload for video or audio."],
            limitations=["Analysis results incomplete for correlation."],
        )

    vid_props = vid_analysis.video_properties
    aud_props = aud_analysis.audio_properties

    # Synchronization Reference & Common Timebase Security Audit:
    # 1. Matching metadata tags (sync_reference, timecode_source) supplied in media files or
    #    client-submitted payloads represent unverified client claims only.
    # 2. Authentication flags (sync_reference_status, sync_authenticated, sync_validated) appearing in
    #    client payloads or container tags MUST NOT be trusted without genuine server-side verification.
    # 3. TruthLens does NOT currently implement a cryptographic signature verification, digital certificate
    #    chain, trusted hardware attestation (e.g. TPM/SE), or PKI trust root for external synchronization.
    # 4. Therefore, all client-supplied synchronization and authentication flags are strictly treated as untrusted claims.
    #    has_shared_time_origin is NEVER set to True based on these flags, and event-level synchronization
    #    for independently uploaded media files is strictly INCONCLUSIVE.
    sync_ref_v = vid_props.tags.get("sync_reference") or vid_props.tags.get("timecode_source")
    sync_ref_a = aud_props.tags.get("sync_reference") or aud_props.tags.get("timecode_source")
    has_claimed_sync_ref = bool(sync_ref_v and sync_ref_a and sync_ref_v == sync_ref_a)

    client_claims_auth = any(
        tags.get(key)
        for tags in (vid_props.tags, aud_props.tags)
        if isinstance(tags, dict)
        for key in (
            "sync_reference_status",
            "sync_authenticated",
            "sync_validated",
            "timecode_authenticated",
            "timecode_validated",
        )
    )

    # Evaluate container creation timestamp relationship
    vid_ts_str = vid_props.tags.get("creation_time") or vid_props.tags.get("date")
    aud_ts_str = aud_props.tags.get("creation_time") or aud_props.tags.get("date")

    ts_offset_sec: float | None = None
    is_temporally_close = False
    if vid_ts_str and aud_ts_str:
        dt_v, tz_v = parse_timestamp_safe(vid_ts_str)
        dt_a, tz_a = parse_timestamp_safe(aud_ts_str)
        if dt_v and dt_a and tz_v != "MISSING" and tz_a != "MISSING":
            ts_offset_sec = round(abs((dt_v - dt_a).total_seconds()), 2)
            is_temporally_close = ts_offset_sec <= 5.0

    # Extract video scene cuts with timestamps
    sampled_map = {f.frame_index: f for f in (vid_analysis.sampled_frames or [])}
    video_cuts: list[tuple[float, str]] = []  # (seconds, formatted)
    if vid_analysis.temporal_analysis and vid_analysis.temporal_analysis.transitions:
        for tr in vid_analysis.temporal_analysis.transitions:
            if tr.is_scene_transition or tr.transition_type == "SCENE_CUT":
                ts_sec = 0.0
                if tr.to_frame_index in sampled_map:
                    ts_sec = sampled_map[tr.to_frame_index].timestamp_seconds
                video_cuts.append((ts_sec, tr.to_timestamp))

    # Extract audio amplitude spikes with timestamps
    audio_spikes: list[tuple[float, str]] = []  # (seconds, formatted)
    if aud_analysis.temporal_analysis and aud_analysis.temporal_analysis.segments:
        for seg in aud_analysis.temporal_analysis.segments:
            if getattr(seg, "is_amplitude_spike", False):
                mid_sec = round((seg.start_seconds + seg.end_seconds) / 2.0, 3)
                audio_spikes.append((mid_sec, seg.start_formatted))

    # Duration comparison
    dur_delta = round(abs(vid_props.duration_seconds - aud_props.duration_seconds), 3)
    dur_comp = {
        "video_duration_seconds": vid_props.duration_seconds,
        "audio_duration_seconds": aud_props.duration_seconds,
        "delta_seconds": dur_delta,
        "durations_match": dur_delta <= 0.5,
    }

    # 1. Require explicit, valid spike-event measurement data
    has_valid_temporal_analysis = bool(
        aud_analysis.temporal_analysis is not None
        and aud_analysis.temporal_analysis.total_segments_evaluated > 0
        and len(aud_analysis.temporal_analysis.segments) > 0
        and aud_analysis.temporal_analysis.amplitude_spikes_detected is not None
        and all(isinstance(getattr(s, "is_amplitude_spike", None), bool) for s in aud_analysis.temporal_analysis.segments)
    )

    if not has_valid_temporal_analysis:
        invalid_obs = [
            "Acoustic amplitude spike measurements are absent, incomplete, or unavailable for this audio stream.",
            "Explicit spike-event measurement data is required for event-level synchronization; analysis is INCONCLUSIVE.",
        ]
        if client_claims_auth:
            invalid_obs.append(
                "Client-supplied metadata contains synchronization authentication claims (e.g., 'sync_reference_status', 'sync_authenticated'). "
                "However, TruthLens does not verify cryptographic signatures or external trust-root attestations; flags are treated as unverified client claims."
            )
        elif has_claimed_sync_ref:
            invalid_obs.append(
                f"Matching synchronization reference tag ('{sync_ref_v}') claimed in metadata, but the reference is unverified and lacks cryptographic attestation."
            )
        invalid_obs.append(
            f"Container stream duration difference is {dur_delta:.2f}s (evaluated independently from event sync)."
        )
        return VideoAudioCorrelation(
            video_evidence_id=video_ev.evidence_id,
            audio_evidence_id=audio_ev.evidence_id,
            video_filename=video_ev.file_name,
            audio_filename=audio_ev.file_name,
            is_embedded_track=False,
            has_shared_time_origin=False,
            tolerance_ms=tolerance_ms,
            total_video_scene_cuts=len(video_cuts),
            total_audio_spikes=0,
            matched_events_count=0,
            unmatched_video_cuts_count=len(video_cuts),
            unmatched_audio_spikes_count=0,
            synchronization_ratio=0.0,
            duration_comparison=dur_comp,
            correlation_status="INCONCLUSIVE",
            observations=invalid_obs,
            limitations=[
                "Event-level synchronization requires decoded temporal segments with valid spike-event measurements.",
                "Container duration difference is an encoding property and does not prove tampering or truncation.",
                "Client-supplied authentication flags (sync_reference_status, sync_authenticated, sync_validated) are unverified claims and cannot establish an authenticated recording timebase without server-side cryptographic attestation.",
                "Matching metadata tags (sync_reference, timecode_source) represent unverified client claims and do not constitute independent authentication of a common recording timebase.",
            ],
        )

    # 2. Independently uploaded audio and video recordings without genuine cryptographic attestation:
    sep_obs: list[str] = [
        "Embedded audio extraction and acoustic analysis are not implemented in the video forensics engine; TruthLens extracts container stream metadata only (has_audio, audio_codec, sample rate, channels).",
        "The submitted audio analysis represents an independently submitted audio stream. A shared native timebase cannot be inferred from container metadata similarities (such as matching codec or duration).",
    ]

    if client_claims_auth:
        sep_obs.append(
            "Client-supplied metadata contains synchronization authentication claims (e.g., 'sync_reference_status', 'sync_authenticated'). "
            "However, TruthLens backend does not perform cryptographic signature verification or external trust-root validation for synchronization references; "
            "all client-submitted authentication flags are treated as untrusted claims."
        )

    if len(audio_spikes) == 0:
        sep_obs.append(
            "No acoustic amplitude spike events were detected in the evaluated audio stream (0 spike events measured). "
            "Without explicit acoustic spike events, event-level synchronization cannot be assessed (INCONCLUSIVE)."
        )

    if len(video_cuts) == 0:
        sep_obs.append(
            "No video scene cut transitions were detected in the sampled video frames (0 scene cuts measured). "
            "Without video cut events, event-level synchronization cannot be assessed (INCONCLUSIVE)."
        )

    if has_claimed_sync_ref:
        sep_obs.append(
            f"Matching synchronization reference tag ('{sync_ref_v}') claimed in metadata, but the reference is unverified and lacks cryptographic attestation. "
            "A matching metadata tag supplied by an independently uploaded file does not establish an authenticated common timebase; event-level synchronization remains unverified (INCONCLUSIVE)."
        )
    elif is_temporally_close and ts_offset_sec is not None:
        sep_obs.append(
            f"Container creation timestamps are temporally close (offset: {ts_offset_sec:.2f}s, Video: {vid_ts_str}, Audio: {aud_ts_str}), "
            "indicating approximate contemporaneous creation. However, temporal proximity alone does not establish a shared clock or synchronized recording origin."
        )
    elif ts_offset_sec is not None:
        sep_obs.append(
            f"Container creation timestamps diverge (offset: {ts_offset_sec:.2f}s, Video: {vid_ts_str}, Audio: {aud_ts_str}). "
            "No shared temporal reference exists between the independent recordings."
        )
    else:
        sep_obs.append(
            "Separate audio and video recordings submitted without an established shared temporal origin."
        )

    sep_obs.append(
        "Without an independently authenticated common time reference (e.g., cryptographic attestation or hardware genlock), event-level synchronization cannot be verified and is INCONCLUSIVE."
    )
    sep_obs.append(
        f"Container stream duration difference is {dur_delta:.2f}s (distinct from event synchronization)."
    )

    limitations = [
        "Client-supplied authentication flags (sync_reference_status, sync_authenticated, sync_validated) are unverified claims and cannot establish an authenticated recording timebase without server-side cryptographic attestation.",
        "Matching metadata tags (sync_reference, timecode_source) represent unverified client claims and do not constitute independent authentication of a common recording timebase.",
        "Temporal proximity alone does not establish a shared clock or synchronized recording origin.",
        "Embedded audio extraction is not implemented; TruthLens does not demux or decode embedded audio tracks from video files.",
        "A shared native timebase cannot be inferred from container metadata similarities (such as matching codec or duration).",
        "Independently submitted audio streams require external synchronization markers (e.g., SMPTE timecode, clapperboard, or genlock) to establish a common time reference.",
        "Container stream duration difference is an encoding/container property and does not constitute proof of truncation, tampering, or synchronization failure.",
    ]

    return VideoAudioCorrelation(
        video_evidence_id=video_ev.evidence_id,
        audio_evidence_id=audio_ev.evidence_id,
        video_filename=video_ev.file_name,
        audio_filename=audio_ev.file_name,
        is_embedded_track=False,
        has_shared_time_origin=False,
        tolerance_ms=tolerance_ms,
        total_video_scene_cuts=len(video_cuts),
        total_audio_spikes=len(audio_spikes),
        matched_events_count=0,
        unmatched_video_cuts_count=len(video_cuts),
        unmatched_audio_spikes_count=len(audio_spikes),
        synchronization_ratio=0.0,
        duration_comparison=dur_comp,
        correlation_status="INCONCLUSIVE",
        observations=sep_obs,
        limitations=limitations,
    )


def correlate_image_to_audio(
    image_ev: EvidencePayloadItem,
    audio_ev: EvidencePayloadItem,
) -> ImageAudioCorrelation:
    """Correlate image and audio evidence strictly via metadata and temporal boundaries."""
    img_analysis = image_ev.image_analysis
    aud_analysis = audio_ev.audio_analysis

    if not img_analysis or not aud_analysis:
        return ImageAudioCorrelation(
            image_evidence_id=image_ev.evidence_id,
            audio_evidence_id=audio_ev.evidence_id,
            image_filename=image_ev.file_name,
            audio_filename=audio_ev.file_name,
            temporal_containment="INCONCLUSIVE",
            device_congruence="UNKNOWN",
            observations=["Missing analysis payload for image or audio."],
            limitations=["Analysis results incomplete for correlation."],
        )

    # Extract image EXIF metadata
    img_ts_str: str | None = None
    img_make: str | None = None
    img_model: str | None = None
    for item in img_analysis.analyses:
        if item.name == "metadata" and item.details:
            img_ts_str = getattr(item.details, "capture_datetime", None)
            img_make = getattr(item.details, "camera_make", None)
            img_model = getattr(item.details, "camera_model", None)
            break

    # Extract audio container metadata
    aud_props = aud_analysis.audio_properties
    aud_ts_str = aud_props.tags.get("creation_time") or aud_props.tags.get("date")
    aud_encoder = aud_props.tags.get("encoder") or aud_props.tags.get("artist")

    # Evaluate temporal containment
    containment = "INCONCLUSIVE"
    delta_sec: float | None = None
    if img_ts_str and aud_ts_str:
        dt_img, _ = parse_timestamp_safe(img_ts_str)
        dt_aud, _ = parse_timestamp_safe(aud_ts_str)
        if dt_img and dt_aud:
            # Strip tzinfo for relative comparison if one is naive and other aware
            dt_i = dt_img.replace(tzinfo=None)
            dt_a = dt_aud.replace(tzinfo=None)
            delta_sec = round((dt_i - dt_a).total_seconds(), 2)
            if 0.0 <= delta_sec <= aud_props.duration_seconds:
                containment = "WITHIN_AUDIO_WINDOW"
            else:
                containment = "OUTSIDE_AUDIO_WINDOW"

    # Evaluate device congruence
    device_congruence = "UNKNOWN"
    if (img_make or img_model) and aud_encoder:
        make_str = f"{img_make or ''} {img_model or ''}".strip().lower()
        enc_str = aud_encoder.lower()
        if any(token in enc_str for token in make_str.split() if len(token) > 2):
            device_congruence = "CONGRUENT"
        else:
            device_congruence = "DIVERGENT"

    observations: list[str] = [
        "Visual content cannot be deterministically matched to acoustic waveforms.",
        "Correlation is strictly restricted to container timestamps, device provenance, and investigation context.",
    ]

    if containment == "WITHIN_AUDIO_WINDOW":
        observations.append(
            f"Image capture timestamp ({img_ts_str}) falls within the audio recording window (+{delta_sec}s from start)."
        )
    elif containment == "OUTSIDE_AUDIO_WINDOW":
        observations.append(
            f"Image capture timestamp ({img_ts_str}) falls outside the audio recording window (offset: {delta_sec}s)."
        )
    else:
        observations.append("Temporal containment could not be verified due to missing timestamp metadata.")

    if device_congruence == "CONGRUENT":
        observations.append("Image camera metadata and audio container encoder show congruent hardware/software markers.")
    elif device_congruence == "DIVERGENT":
        observations.append("Image camera metadata and audio container encoder suggest divergent hardware/software sources.")

    limitations = [
        "No direct mathematical or physical relationship exists between image pixels and audio frequencies.",
        "Container timestamps can be modified during re-encoding or file copying.",
    ]

    return ImageAudioCorrelation(
        image_evidence_id=image_ev.evidence_id,
        audio_evidence_id=audio_ev.evidence_id,
        image_filename=image_ev.file_name,
        audio_filename=audio_ev.file_name,
        correlation_scope="METADATA_AND_CHRONOLOGY_ONLY",
        temporal_containment=containment,
        time_delta_seconds=delta_sec,
        device_congruence=device_congruence,
        observations=observations,
        limitations=limitations,
    )


def build_unified_chronology(evidence_items: list[EvidencePayloadItem]) -> list[ChronologicalEvent]:
    """Build a unified incident chronology preserving timezone veracity."""
    events: list[ChronologicalEvent] = []

    for ev in evidence_items:
        ts_raw: str | None = None
        ts_source = "UNAVAILABLE"
        duration_sec: float | None = None
        event_type: Literal["point_in_time", "recording_interval", "text_note"] = "point_in_time"
        desc = ""

        if ev.media_type == "image" and ev.image_analysis:
            for item in ev.image_analysis.analyses:
                if item.name == "metadata" and item.details:
                    ts_raw = getattr(item.details, "capture_datetime", None)
                    if ts_raw:
                        ts_source = "EXIF:capture_datetime"
                    break
            event_type = "point_in_time"
            desc = f"Image capture ({ev.image_analysis.image_properties.format} {ev.image_analysis.image_properties.width}x{ev.image_analysis.image_properties.height})"

        elif ev.media_type == "video" and ev.video_analysis:
            props = ev.video_analysis.video_properties
            ts_raw = props.tags.get("creation_time") or props.tags.get("date")
            if ts_raw:
                ts_source = "Container:creation_time"
            event_type = "recording_interval"
            duration_sec = props.duration_seconds
            desc = f"Video recording ({props.container_format} {props.resolution}, {props.duration_formatted})"

        elif ev.media_type == "audio" and ev.audio_analysis:
            props = ev.audio_analysis.audio_properties
            ts_raw = props.tags.get("creation_time") or props.tags.get("date")
            if ts_raw:
                ts_source = "Container:creation_time"
            event_type = "recording_interval"
            duration_sec = props.duration_seconds
            desc = f"Audio recording ({props.format} {props.codec}, {props.duration_formatted})"

        elif ev.media_type == "text" and ev.text_analysis:
            # Never treat user-supplied claimed_timestamp or textual dates as authenticated provenance
            ts_raw = None
            ts_source = "UNAVAILABLE_FOR_PLAIN_TEXT"
            event_type = "text_note"
            duration_sec = None
            desc = (
                f"Text & context note ({ev.text_analysis.provenance.input_mode}, "
                f"{ev.text_analysis.statistics.word_count} words; textual timestamps are unverified claims)"
            )

        dt, tz_status = parse_timestamp_safe(ts_raw)
        ts_utc_iso: str | None = None
        if dt:
            if tz_status == "UTC_VERIFIED":
                ts_utc_iso = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            elif tz_status == "TIMEZONE_PRESERVED":
                ts_utc_iso = dt.isoformat()
            else:
                # UNKNOWN_TIMEZONE: keep naive ISO format without fabricating UTC 'Z'
                ts_utc_iso = dt.strftime("%Y-%m-%dT%H:%M:%S (local)")

        events.append(
            ChronologicalEvent(
                evidence_id=ev.evidence_id,
                media_type=ev.media_type,
                filename=ev.file_name,
                event_type=event_type,
                timestamp_raw=ts_raw,
                timestamp_utc=ts_utc_iso,
                timestamp_source=ts_source,
                timezone_status=tz_status,
                duration_seconds=duration_sec,
                description=desc,
            )
        )

    # Sort events: valid timestamps first (by ISO string), followed by missing timestamps
    def sort_key(e: ChronologicalEvent) -> tuple[int, str]:
        if e.timestamp_utc:
            return (0, e.timestamp_utc)
        return (1, e.evidence_id)

    events.sort(key=sort_key)
    return events


def synthesize_unified_assessment(
    evidence_items: list[EvidencePayloadItem],
    img_vid_corrs: list[ImageVideoCorrelation],
    vid_aud_corrs: list[VideoAudioCorrelation],
    img_aud_corrs: list[ImageAudioCorrelation],
    chronology: list[ChronologicalEvent],
) -> UnifiedAssessment:
    """Synthesize findings across all cross-modal evaluations."""
    modalities = sorted(list(set(e.media_type for e in evidence_items)))
    supporting: list[str] = []
    conflicting: list[str] = []
    inconclusive: list[str] = []

    # Process Image <-> Video findings
    for corr in img_vid_corrs:
        if corr.match_classification == "EXACT_HASH_MATCH":
            supporting.append(
                f"Image '{corr.image_filename}' exact perceptual dHash match (0 bit distance) with video '{corr.video_filename}' frame #{corr.closest_frame_index}."
            )
        elif corr.match_classification == "SIMILARITY_CANDIDATE":
            supporting.append(
                f"Image '{corr.image_filename}' exhibits {(corr.visual_similarity_score * 100):.1f}% dHash bit agreement with video '{corr.video_filename}' frame #{corr.closest_frame_index}."
            )
        elif corr.match_classification == "INCONCLUSIVE":
            inconclusive.append(
                f"Image-to-video comparison for '{corr.image_filename}' and '{corr.video_filename}' was inconclusive."
            )

    # Process Video <-> Audio findings
    for corr in vid_aud_corrs:
        if corr.correlation_status == "SYNCHRONIZED_CUTS_OBSERVED":
            supporting.append(
                f"Video '{corr.video_filename}' and audio '{corr.audio_filename}' show {corr.matched_events_count} co-occurring cut/transient transitions."
            )
        elif corr.correlation_status == "ASYNCHRONOUS_AUDIO_TRACK":
            supporting.append(
                f"Video '{corr.video_filename}' cuts do not co-occur with audio transients in '{corr.audio_filename}' (continuous acoustic background observed)."
            )
        elif corr.correlation_status == "INCONCLUSIVE":
            inconclusive.append(
                f"Video-to-audio correlation for '{corr.video_filename}' and '{corr.audio_filename}' is inconclusive (no shared temporal origin)."
            )

        if not corr.duration_comparison.get("durations_match", True):
            conflicting.append(
                f"Duration discrepancy ({corr.duration_comparison.get('delta_seconds')}s) observed between video '{corr.video_filename}' and audio '{corr.audio_filename}'."
            )

    # Process Image <-> Audio findings
    for corr in img_aud_corrs:
        if corr.temporal_containment == "OUTSIDE_AUDIO_WINDOW":
            conflicting.append(
                f"Image '{corr.image_filename}' timestamp falls outside the recorded window of audio '{corr.audio_filename}'."
            )
        elif corr.temporal_containment == "WITHIN_AUDIO_WINDOW":
            supporting.append(
                f"Image '{corr.image_filename}' timestamp is temporally contained within audio '{corr.audio_filename}' duration."
            )
        else:
            inconclusive.append(
                f"Image-to-audio temporal relationship for '{corr.image_filename}' and '{corr.audio_filename}' is inconclusive."
            )

    # Unsupported Text <-> Media / Text <-> Text pairs must explicitly remain INCONCLUSIVE
    for i in range(len(evidence_items)):
        for j in range(i + 1, len(evidence_items)):
            item_a = evidence_items[i]
            item_b = evidence_items[j]
            if item_a.media_type != "text" and item_b.media_type != "text":
                continue
            if item_a.media_type == "text" and item_b.media_type == "text":
                inconclusive.append(
                    f"Text-to-text relationship between '{item_a.file_name}' and '{item_b.file_name}' is INCONCLUSIVE: automated semantic or authorship correlation across text notes is not supported."
                )
            else:
                text_ev = item_a if item_a.media_type == "text" else item_b
                other_ev = item_b if item_a.media_type == "text" else item_a
                inconclusive.append(
                    f"Text-to-{other_ev.media_type} relationship between '{text_ev.file_name}' and '{other_ev.file_name}' is INCONCLUSIVE: automated correlation between plain text notes and {other_ev.media_type} media is not supported."
                )

    # Determine assessment status
    if conflicting:
        status: Literal["COMPLETE", "INCONCLUSIVE", "REQUIRES_REVIEW"] = "REQUIRES_REVIEW"
        summary = (
            f"Cross-modal evaluation completed with {len(conflicting)} contradictory or divergent observation(s) "
            f"requiring investigator review."
        )
    elif (
        not supporting
        and all(c.match_classification == "INCONCLUSIVE" for c in img_vid_corrs)
        and all(c.correlation_status == "INCONCLUSIVE" for c in vid_aud_corrs)
        and all(c.temporal_containment == "INCONCLUSIVE" for c in img_aud_corrs)
    ):
        status = "INCONCLUSIVE"
        summary = (
            "Cross-modal analysis yielded inconclusive results across all evaluated evidence pairs "
            "due to missing metadata, unestablished temporal origins, unsupported modality pairs, or low-texture content."
        )
    else:
        status = "COMPLETE"
        summary = (
            f"Cross-modal analysis completed across {len(evidence_items)} evidence items ({', '.join(modalities)}). "
            f"{len(supporting)} corroborating observation(s) identified."
        )

    overall_limitations = [
        "Cross-modal synthesis establishes correlation and consistency; it does not constitute an automated proof of authenticity.",
        "Individual modality forensic conclusions remain independent and are not superseded by cross-modal correlation.",
        "Analysis uses submitted client payloads without independent re-ingestion of source files.",
    ]

    return UnifiedAssessment(
        status=status,
        evidence_count=len(evidence_items),
        modalities_present=modalities,
        supporting_observations=supporting,
        conflicting_observations=conflicting,
        inconclusive_observations=inconclusive,
        executive_summary=summary,
        overall_limitations=overall_limitations,
    )


def run_cross_modal_correlation(request: CrossModalCorrelateRequest) -> CrossModalCorrelateResponse:
    """Execute complete cross-modal correlation across submitted evidence items."""
    start_time = time.perf_counter()
    items = request.evidence_items
    tol_ms = request.time_sync_tolerance_ms

    img_vid_corrs: list[ImageVideoCorrelation] = []
    vid_aud_corrs: list[VideoAudioCorrelation] = []
    img_aud_corrs: list[ImageAudioCorrelation] = []

    # Evaluate all pairwise combinations (i < j)
    n = len(items)
    for i in range(n):
        for j in range(i + 1, n):
            item_a = items[i]
            item_b = items[j]

            # Image <-> Video
            if item_a.media_type == "image" and item_b.media_type == "video":
                img_vid_corrs.append(correlate_image_to_video(item_a, item_b))
            elif item_a.media_type == "video" and item_b.media_type == "image":
                img_vid_corrs.append(correlate_image_to_video(item_b, item_a))

            # Video <-> Audio
            elif item_a.media_type == "video" and item_b.media_type == "audio":
                vid_aud_corrs.append(correlate_video_to_audio(item_a, item_b, tolerance_ms=tol_ms))
            elif item_a.media_type == "audio" and item_b.media_type == "video":
                vid_aud_corrs.append(correlate_video_to_audio(item_b, item_a, tolerance_ms=tol_ms))

            # Image <-> Audio
            elif item_a.media_type == "image" and item_b.media_type == "audio":
                img_aud_corrs.append(correlate_image_to_audio(item_a, item_b))
            elif item_a.media_type == "audio" and item_b.media_type == "image":
                img_aud_corrs.append(correlate_image_to_audio(item_b, item_a))

    chronology = build_unified_chronology(items)
    assessment = synthesize_unified_assessment(
        items,
        img_vid_corrs,
        vid_aud_corrs,
        img_aud_corrs,
        chronology,
    )

    elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
    corr_id = f"cmc_{uuid.uuid4().hex[:12]}"

    return CrossModalCorrelateResponse(
        success=True,
        application="TruthLens",
        module="cross_modal_forensics",
        correlation_id=corr_id,
        investigation_id=request.investigation_id,
        evidence_count=len(items),
        image_video_correlations=img_vid_corrs,
        video_audio_correlations=vid_aud_corrs,
        image_audio_correlations=img_aud_corrs,
        chronological_timeline=chronology,
        assessment=assessment,
        disclosures=CROSS_MODAL_DISCLOSURES,
        processing_duration_ms=elapsed_ms,
    )
