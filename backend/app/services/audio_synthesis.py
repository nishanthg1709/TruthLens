"""Audio forensic assessment synthesis, integrity verification, and explainability disclosures."""

from __future__ import annotations

from app.models.schemas import (
    AudioForensicAssessment,
    AudioIntegrity,
    AudioProperties,
    AudioTemporalAnalysis,
    FrequencyAnalysis,
    SignalQualityIndicators,
    WaveformAnalysis,
)


def build_audio_integrity(
    server_sha256: str,
    client_sha256: str | None = None,
) -> AudioIntegrity:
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

    return AudioIntegrity(
        sha256=normalized_server,
        client_sha256=normalized_client,
        matches_client_hash=matches,
        integrity_status=status,
        statement=statement,
    )


def build_audio_assessment(
    properties: AudioProperties,
    integrity: AudioIntegrity,
    waveform: WaveformAnalysis,
    frequency: FrequencyAnalysis,
    temporal: AudioTemporalAnalysis,
    quality: SignalQualityIndicators,
) -> AudioForensicAssessment:
    """Synthesize acoustic signals, waveform characteristics, and spectral indicators into an explainable assessment."""
    anomalies: list[str] = []
    summary_parts: list[str] = [
        f"Audio forensic evaluation completed for {properties.codec.upper()} bitstream "
        f"({properties.duration_formatted}, {properties.sample_rate} Hz, {properties.channel_layout})."
    ]

    status = "COMPLETE"

    if integrity.integrity_status == "MISMATCH":
        status = "REQUIRES_REVIEW"
        anomalies.append("Cryptographic custody mismatch detected between client reference and ingested bitstream.")
        summary_parts.append("Custody verification failed.")

    if properties.duration_seconds == 0.0 or waveform.peak_amplitude == 0.0:
        status = "INCONCLUSIVE"
        summary_parts.append("Audio stream contains zero signal energy or negligible duration.")

    if waveform.is_clipping_detected:
        anomalies.append(
            f"Digital clipping detected across {waveform.clipping_sample_count} sample(s) "
            f"({waveform.clipping_percentage:.3f}% of total). Suggests recording overload or aggressive brickwall limiting."
        )

    if temporal.amplitude_spikes_detected > 0:
        anomalies.append(
            f"{temporal.amplitude_spikes_detected} abrupt temporal transition step(s) "
            f"exceeding 18 dB detected (peak delta: {temporal.max_step_delta_db:.1f} dB at {temporal.max_step_delta_timestamp}). "
            "May indicate splices, edits, or transient acoustic events."
        )
        if temporal.amplitude_spikes_detected >= 3:
            status = "REQUIRES_REVIEW"

    if quality.distortion_risk == "ELEVATED":
        status = "REQUIRES_REVIEW"
        anomalies.append("Elevated signal distortion risk identified from clipping and compressed dynamic crest factor.")

    if quality.channel_imbalance_db is not None and quality.channel_imbalance_db >= 8.0:
        anomalies.append(
            f"Significant stereo channel imbalance observed ({quality.channel_imbalance_db:.1f} dB delta). "
            "Suggests asymmetric recording environment, directional mic, or single-channel processing."
        )

    if quality.estimated_high_frequency_cutoff_hz is not None:
        anomalies.append(
            f"Acoustic frequency roll-off detected near {round(quality.estimated_high_frequency_cutoff_hz / 1000, 1)} kHz. "
            "Characteristic of lossy perceptual encoding (e.g., MP3/AAC)."
        )

    if status == "COMPLETE":
        summary_parts.append(
            f"Signal dynamics are consistent with standard acoustic playback "
            f"(crest factor: {waveform.crest_factor_db:.1f} dB, dynamic range: {waveform.dynamic_range_db:.1f} dB, "
            f"spectral centroid: {frequency.spectral_centroid_hz:.0f} Hz)."
        )
    elif status == "REQUIRES_REVIEW":
        summary_parts.append(
            f"Review recommended due to {len(anomalies)} identified acoustic or integrity anomalies."
        )

    limitations = [
        "Acoustic signal measurements reflect physical waveform properties and do not prove or disprove AI voice synthesis.",
        "Lossy perceptual compression (e.g., MP3, AAC, OGG) inherently discards high-frequency details and alters phase spectra.",
        "Microphone frequency response, environmental reverberation, and telephony band-limiting naturally shape acoustic distributions.",
        "Authenticity verification requires corroborating cryptographic chain of custody with provenance context.",
    ]

    return AudioForensicAssessment(
        status=status,
        summary=" ".join(summary_parts),
        clipping_detected=waveform.is_clipping_detected,
        spikes_detected=temporal.amplitude_spikes_detected,
        anomalies_detected=anomalies,
        limitations=limitations,
    )


def get_audio_disclosures() -> list[str]:
    """Standard disclosures and evidence handling notices for audio forensics."""
    return [
        "All acoustic and frequency domain calculations are computed deterministically from decoded 32-bit floating-point PCM.",
        "TruthLens does not output speculative authenticity percentages or fabricate binary deepfake classifications.",
        "Acoustic metrics must be interpreted in conjunction with container metadata, SHA-256 custody, and external provenance records.",
    ]
