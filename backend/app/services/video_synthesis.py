"""Video forensic assessment synthesis, integrity verification, and explainability disclosures."""

from __future__ import annotations

from typing import Any

from app.models.schemas import (
    TemporalAnalysis,
    VideoForensicAssessment,
    VideoFrameAnalysis,
    VideoIntegrity,
    VideoProperties,
)


def build_video_integrity(
    server_sha256: str,
    client_sha256: str | None = None,
) -> VideoIntegrity:
    """Evaluate cryptographic file integrity and custody match."""
    normalized_server = server_sha256.lower().strip()
    normalized_client = client_sha256.lower().strip() if client_sha256 else None

    if normalized_client:
        matches = normalized_server == normalized_client
        if matches:
            status = "VERIFIED"
            statement = (
                "Server SHA-256 matches the client-calculated cryptographic digest. "
                "Transmission integrity and original bitstream custody verified."
            )
        else:
            status = "MISMATCH"
            statement = (
                f"Digest mismatch: Server ({normalized_server[:16]}...) does not match "
                f"client reference ({normalized_client[:16]}...). Possible transmission corruption."
            )
    else:
        matches = None
        status = "UNVERIFIED"
        statement = (
            "Cryptographic SHA-256 calculated on ingest for chain-of-custody logging. "
            "No client pre-upload reference digest provided for bilateral verification."
        )

    return VideoIntegrity(
        sha256=normalized_server,
        client_sha256=normalized_client,
        matches_client_hash=matches,
        integrity_status=status,
        statement=statement,
    )


def build_video_assessment(
    properties: VideoProperties,
    integrity: VideoIntegrity,
    frames: list[VideoFrameAnalysis],
    temporal: TemporalAnalysis,
) -> VideoForensicAssessment:
    """Synthesize video properties, integrity, and temporal signals into an explainable assessment."""
    duplicate_count = sum(1 for f in frames if f.is_duplicate_of_index is not None)

    summary_statements: list[str] = [
        f"Video analysis completed for {properties.resolution} {properties.video_codec.upper()} stream "
        f"({properties.duration_formatted}, {properties.fps:.1f} fps).",
    ]

    if integrity.integrity_status == "MISMATCH":
        status = "REQUIRES_REVIEW"
        summary_statements.append("WARNING: Ingest hash mismatch warrants investigation into transmission integrity.")
    elif duplicate_count > 0 or temporal.frozen_intervals_detected >= 2:
        status = "REQUIRES_REVIEW"
        summary_statements.append(
            f"Observed {temporal.frozen_intervals_detected} static/frozen interval(s) "
            f"and {duplicate_count} near-duplicate frame sample(s)."
        )
    elif temporal.scene_cuts_detected > 0:
        status = "COMPLETE"
        summary_statements.append(
            f"Observed {temporal.scene_cuts_detected} abrupt visual transition(s) consistent with scene cuts or edits."
        )
    else:
        status = "COMPLETE"
        summary_statements.append("Temporal continuity remained steady across all evaluated sample intervals.")

    limitations = [
        "Frame sampling examines discrete temporal points. Brief single-frame splices between sample intervals cannot be ruled out.",
        "Scene transitions and visual cuts are standard editorial practices and do not alone prove synthetic manipulation or deception.",
        "Lossy video compression codecs (AVC/HEVC/VP9 GOPs) inherently generate quantization noise and block boundaries.",
        "Automated AI deepfake classification models are not active for this engine. Results reflect objective signal measurements only.",
        "Audio track acoustic verification requires independent audio analysis.",
    ]

    return VideoForensicAssessment(
        status=status,
        summary=" ".join(summary_statements),
        scene_transition_count=temporal.scene_cuts_detected,
        frozen_frame_count=temporal.frozen_intervals_detected,
        duplicate_frame_count=duplicate_count,
        limitations=limitations,
    )


def get_video_disclosures() -> list[str]:
    """Standardized disclosures for video forensic findings."""
    return [
        "TruthLens does not produce speculative authenticity percentages or automated binary deepfake verdicts.",
        "Measurements (MAD delta, luminance, dHash, and stream metadata) reflect computed physical and mathematical properties.",
        "Findings must be evaluated in contextual alignment with metadata provenance, audio corroboration, and external records.",
    ]
