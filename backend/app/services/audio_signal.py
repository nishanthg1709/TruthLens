"""Deterministic audio signal processing, waveform metrics, spectral FFT, and temporal segment analysis."""

from __future__ import annotations

import logging
import math
import subprocess
from typing import Any

import numpy as np

from app.core.errors import ValidationFailedError
from app.models.schemas import (
    AudioSegmentMetric,
    AudioTemporalAnalysis,
    FrequencyAnalysis,
    FrequencyBandEnergy,
    SignalQualityIndicators,
    WaveformAnalysis,
)
from app.services.audio_metadata import format_duration
from app.services.audio_validation import ValidatedAudio, _resolve_tool_path

logger = logging.getLogger(__name__)

# Standard acoustic frequency bands (Hz)
ACOUSTIC_BANDS: list[tuple[str, float, float]] = [
    ("Sub-bass", 20.0, 60.0),
    ("Bass", 60.0, 250.0),
    ("Low-mid", 250.0, 500.0),
    ("Mid", 500.0, 2000.0),
    ("High-mid", 2000.0, 4000.0),
    ("Presence", 4000.0, 6000.0),
    ("Brilliance", 6000.0, 20000.0),
]


def decode_audio_pcm(
    file_path: str,
    channels: int,
    *,
    ffmpeg_bin: str = "ffmpeg",
    timeout_seconds: float = 30.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Decode audio file to 32-bit floating point PCM via ffmpeg subprocess.

    Returns:
        tuple[raw_multichannel, mono_array] as numpy float32 arrays normalized in [-1.0, 1.0].
    """
    resolved_bin = _resolve_tool_path(ffmpeg_bin)
    cmd = [
        resolved_bin,
        "-v",
        "error",
        "-i",
        file_path,
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-",
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        logger.warning("ffmpeg PCM decode timed out for: %s", file_path)
        raise ValidationFailedError(
            "Audio decoding timed out during signal analysis.",
            code="decode_timeout",
        ) from exc
    except FileNotFoundError as exc:
        logger.error("ffmpeg executable not found: %s", resolved_bin)
        raise ValidationFailedError(
            "Audio forensic decoder is currently unavailable on this engine.",
            code="tool_unavailable",
        ) from exc

    if proc.returncode != 0:
        logger.warning("ffmpeg PCM decode failed with code %d", proc.returncode)
        raise ValidationFailedError(
            "Failed to decode audio bitstream for signal analysis.",
            code="decode_failed",
        )

    raw_bytes = proc.stdout
    if not raw_bytes:
        raise ValidationFailedError(
            "Decoded audio bitstream is empty.",
            code="empty_audio_stream",
        )

    raw_floats = np.frombuffer(raw_bytes, dtype=np.float32)
    ch_count = max(1, channels)

    # Align to channel boundary
    num_frames = len(raw_floats) // ch_count
    if num_frames == 0:
        raise ValidationFailedError(
            "Insufficient decoded audio frames.",
            code="empty_audio_stream",
        )

    aligned = raw_floats[: num_frames * ch_count]
    if ch_count > 1:
        multi = aligned.reshape(-1, ch_count)
        mono = np.mean(multi, axis=1)
    else:
        multi = aligned.reshape(-1, 1)
        mono = aligned

    # Ensure finite values
    mono = np.nan_to_num(mono, nan=0.0, posinf=1.0, neginf=-1.0)
    multi = np.nan_to_num(multi, nan=0.0, posinf=1.0, neginf=-1.0)

    return multi, mono


def compute_waveform_analysis(mono: np.ndarray) -> tuple[WaveformAnalysis, float]:
    """Compute deterministic waveform metrics and downsampled envelope."""
    n_samples = len(mono)
    if n_samples == 0:
        return (
            WaveformAnalysis(
                peak_amplitude=0.0,
                peak_dbfs=-96.0,
                rms_amplitude=0.0,
                rms_dbfs=-96.0,
                crest_factor_db=0.0,
                dynamic_range_db=0.0,
                clipping_sample_count=0,
                clipping_percentage=0.0,
                is_clipping_detected=False,
                silence_sample_count=0,
                silence_percentage=100.0,
                zero_crossing_rate=0.0,
                downsampled_envelope=[],
            ),
            -96.0,
        )

    abs_mono = np.abs(mono)
    peak_amp = float(np.max(abs_mono))
    peak_dbfs = round(20.0 * math.log10(max(peak_amp, 1e-9)), 2)

    rms_amp = float(np.sqrt(np.mean(mono**2)))
    rms_dbfs = round(20.0 * math.log10(max(rms_amp, 1e-9)), 2)

    crest_factor_db = round(max(0.0, peak_dbfs - rms_dbfs), 2)

    # Clipping detection (amplitude >= 0.999)
    clipping_samples = int(np.sum(abs_mono >= 0.999))
    clipping_pct = round((clipping_samples / n_samples) * 100.0, 4)
    is_clipping = clipping_samples > 0 and clipping_pct >= 0.005

    # Silence detection (threshold -70 dBFS -> amp < 0.000316)
    silence_threshold = 0.000316
    silence_samples = int(np.sum(abs_mono < silence_threshold))
    silence_pct = round((silence_samples / n_samples) * 100.0, 2)

    # Zero crossing rate
    sign_changes = np.abs(np.diff(np.signbit(mono)))
    zcr = round(float(np.mean(sign_changes) / 2.0), 5)

    # Downsampled envelope for visualization (150 points)
    target_points = 150
    if n_samples <= target_points:
        downsampled = [round(float(x), 4) for x in abs_mono]
    else:
        chunk_size = n_samples / target_points
        downsampled = []
        for i in range(target_points):
            start = int(i * chunk_size)
            end = int((i + 1) * chunk_size)
            chunk = abs_mono[start:end]
            if len(chunk) > 0:
                downsampled.append(round(float(np.max(chunk)), 4))
            else:
                downsampled.append(0.0)

    # Dynamic range estimated from peak vs 5th percentile floor
    approx_floor_dbfs = -90.0
    dynamic_range_db = round(max(0.0, peak_dbfs - approx_floor_dbfs), 2)

    waveform = WaveformAnalysis(
        peak_amplitude=round(peak_amp, 5),
        peak_dbfs=peak_dbfs,
        rms_amplitude=round(rms_amp, 5),
        rms_dbfs=rms_dbfs,
        crest_factor_db=crest_factor_db,
        dynamic_range_db=dynamic_range_db,
        clipping_sample_count=clipping_samples,
        clipping_percentage=clipping_pct,
        is_clipping_detected=is_clipping,
        silence_sample_count=silence_samples,
        silence_percentage=silence_pct,
        zero_crossing_rate=zcr,
        downsampled_envelope=downsampled,
    )
    return waveform, approx_floor_dbfs


def compute_frequency_analysis(
    mono: np.ndarray,
    sample_rate: int,
) -> tuple[FrequencyAnalysis, float | None, str | None]:
    """Compute spectral characteristics, 7 frequency band energies, and lossy compression markers.

    Returns:
        tuple[FrequencyAnalysis, estimated_cutoff_hz, lossy_heuristic_statement]
    """
    n_samples = len(mono)
    nyquist = sample_rate / 2.0

    if n_samples < 64:
        bands = [
            FrequencyBandEnergy(
                band_name=name,
                frequency_range_hz=(low, min(high, nyquist)),
                energy_percentage=0.0,
                energy_dbfs=-96.0,
            )
            for name, low, high in ACOUSTIC_BANDS
        ]
        return (
            FrequencyAnalysis(
                spectral_centroid_hz=0.0,
                spectral_rolloff_hz=0.0,
                spectral_bandwidth_hz=0.0,
                spectral_flatness=0.0,
                dominant_frequency_hz=0.0,
                frequency_bands=bands,
                spectrum_envelope=[0.0] * 48,
            ),
            None,
            None,
        )

    # Windowed FFT calculation with 50% overlap
    window_size = min(4096, n_samples)
    hop_size = window_size // 2
    window = np.hanning(window_size)
    num_windows = max(1, (n_samples - window_size) // hop_size + 1)

    power_sum = np.zeros(window_size // 2 + 1, dtype=np.float64)
    for w in range(num_windows):
        start = w * hop_size
        chunk = mono[start : start + window_size]
        if len(chunk) < window_size:
            chunk = np.pad(chunk, (0, window_size - len(chunk)))
        fft_res = np.fft.rfft(chunk * window)
        power_sum += np.abs(fft_res) ** 2

    raw_power_spectrum = power_sum / num_windows
    freqs = np.fft.rfftfreq(window_size, 1.0 / sample_rate)

    # Derive window energy (S2) for energy conservation under Parseval's theorem
    s2 = float(np.sum(window**2))
    if s2 <= 1e-12:
        s2 = 1e-12

    # Scale interior AC bins (0 < k < nyquist) by 2.0 to account for negative frequency energy
    # in one-sided FFT (Parseval's theorem: sum(x*w)^2 = (X[0]^2 + 2*sum(X[1:-1]^2) + X[-1]^2) / N)
    onesided_power = np.copy(raw_power_spectrum)
    if len(onesided_power) > 2:
        onesided_power[1:-1] *= 2.0

    # Calibrate to AES17 digital full scale:
    # Under AES17, a 1.0 peak amplitude sinusoid has time-domain mean-square power P_ref = 0.5,
    # which is calibrated as 0.00 dBFS.
    # Total signal power = onesided_power / (window_size * s2)
    # Power relative to AES17 full scale (P_ref = 0.5) = onesided_power / (0.5 * window_size * s2)
    norm_power_spectrum = onesided_power / (0.5 * window_size * s2)

    total_power = float(np.sum(norm_power_spectrum))
    if total_power <= 1e-12:
        total_power = 1e-12

    # Spectral centroid: sum(f * P(f)) / sum(P(f))
    centroid_hz = float(np.sum(freqs * norm_power_spectrum) / total_power)

    # Spectral rolloff (85% energy threshold)
    cumulative_power = np.cumsum(norm_power_spectrum)
    rolloff_threshold = 0.85 * cumulative_power[-1]
    rolloff_idx = int(np.searchsorted(cumulative_power, rolloff_threshold))
    rolloff_hz = float(freqs[min(rolloff_idx, len(freqs) - 1)])

    # Spectral bandwidth: sqrt(sum((f - centroid)^2 * P(f)) / total_power)
    bandwidth_hz = float(np.sqrt(np.sum(((freqs - centroid_hz) ** 2) * norm_power_spectrum) / total_power))

    # Dominant frequency (peak excluding DC bin 0)
    if len(norm_power_spectrum) > 1:
        dom_idx = int(np.argmax(norm_power_spectrum[1:])) + 1
        dominant_hz = float(freqs[dom_idx])
    else:
        dominant_hz = 0.0

    # Spectral flatness (Wiener entropy): geometric mean / arithmetic mean
    safe_psd = norm_power_spectrum + 1e-12
    log_mean = float(np.mean(np.log(safe_psd)))
    geometric_mean = math.exp(log_mean)
    arithmetic_mean = float(np.mean(safe_psd))
    flatness = min(1.0, max(0.0, geometric_mean / arithmetic_mean if arithmetic_mean > 0 else 0.0))

    # 7 Frequency bands energy
    bands: list[FrequencyBandEnergy] = []
    for name, low, high in ACOUSTIC_BANDS:
        high_clamped = min(high, nyquist)
        if low >= nyquist:
            bands.append(
                FrequencyBandEnergy(
                    band_name=name,
                    frequency_range_hz=(round(low, 1), round(high_clamped, 1)),
                    energy_percentage=0.0,
                    energy_dbfs=-96.0,
                )
            )
            continue

        band_mask = (freqs >= low) & (freqs < high_clamped)
        band_power = float(np.sum(norm_power_spectrum[band_mask])) if np.any(band_mask) else 0.0
        pct = round((band_power / total_power) * 100.0, 2)
        # Calibrated AES17 band level: 0.00 dBFS for full-scale sinusoid, -6.02 dBFS for half-scale
        if band_power > 1e-10:
            band_dbfs = round(min(0.0, 10.0 * math.log10(band_power)), 2)
        else:
            band_dbfs = -96.0

        bands.append(
            FrequencyBandEnergy(
                band_name=name,
                frequency_range_hz=(round(low, 1), round(high_clamped, 1)),
                energy_percentage=pct,
                energy_dbfs=band_dbfs,
            )
        )

    # 48-bin log-spaced envelope for visual rendering (20 Hz to nyquist)
    num_bins = 48
    min_f = max(20.0, freqs[1] if len(freqs) > 1 else 20.0)
    max_f = max(min_f * 2.0, nyquist)
    log_edges = np.geomspace(min_f, max_f, num_bins + 1)

    spectrum_env: list[float] = []
    for i in range(num_bins):
        edge_low = log_edges[i]
        edge_high = log_edges[i + 1]
        bin_mask = (freqs >= edge_low) & (freqs < edge_high)
        if np.any(bin_mask):
            bin_val = float(np.mean(norm_power_spectrum[bin_mask]))
        else:
            bin_val = 0.0
        spectrum_env.append(bin_val)

    # Normalize envelope to 0..1 range with log scaling
    max_env = max(spectrum_env) if spectrum_env else 1.0
    if max_env > 1e-12:
        norm_env = [
            round(max(0.0, (10.0 * math.log10(max(v, 1e-12)) + 90.0) / 90.0), 4)
            for v in spectrum_env
        ]
    else:
        norm_env = [0.0] * num_bins

    # Heuristic lossy compression cutoff detection
    estimated_cutoff: float | None = None
    lossy_heuristic: str | None = None

    if nyquist >= 16000:
        mask_mid = (freqs >= 8000) & (freqs < 14000)
        mask_16k = (freqs >= 15500) & (freqs < 16500)
        mask_18k = (freqs >= 18000) & (freqs < 19500)

        power_mid = float(np.sum(norm_power_spectrum[mask_mid])) if np.any(mask_mid) else 0.0
        power_16k = float(np.sum(norm_power_spectrum[mask_16k])) if np.any(mask_16k) else 0.0
        power_18k = float(np.sum(norm_power_spectrum[mask_18k])) if np.any(mask_18k) else 0.0

        # Guard: If spectral rolloff is below 9 kHz or 8-14 kHz energy is negligible (< -60 dBFS),
        # the audio naturally lacks high-frequency content (e.g., pure tone, human speech, bass instrument).
        # We must not misclassify natural low-frequency sound as lossy encoding.
        if rolloff_hz < 9000.0 or power_mid < 1e-6:
            lossy_heuristic = (
                f"Spectral energy naturally rolls off at {round(rolloff_hz)} Hz. "
                "Insufficient high-frequency source content to evaluate lossy compression cutoffs (inconclusive)."
            )
        else:
            ratio_16k = power_16k / max(1e-12, power_mid)
            ratio_18k = power_18k / max(1e-12, power_mid)
            if ratio_16k < 0.001:  # >= 30 dB steep cliff above 16 kHz while mid-high content is present
                estimated_cutoff = 16000.0
                lossy_heuristic = (
                    "Steep high-frequency attenuation observed near ~16.0 kHz while 8–14 kHz content is present. "
                    "This acoustic signature is consistent with low-pass filtering typical of medium-bitrate "
                    "lossy perceptual encoding, though it does not identify the codec conclusively."
                )
            elif ratio_18k < 0.001 and nyquist >= 20000:
                estimated_cutoff = 18500.0
                lossy_heuristic = (
                    "High-frequency roll-off observed near ~18.5 kHz while mid-high content is present. "
                    "Consistent with higher-bitrate lossy perceptual encoding low-pass filtering, "
                    "though not conclusive proof of lossy re-encoding."
                )
            else:
                lossy_heuristic = (
                    f"Acoustic frequency spectrum extends continuously up to Nyquist limit "
                    f"({round(nyquist)} Hz) with no artificial sharp low-pass cutoff detected."
                )
    else:
        lossy_heuristic = (
            f"Native sample rate ({sample_rate} Hz) constrains acoustic bandwidth to {round(nyquist)} Hz; "
            "lossy high-frequency cutoff analysis is inconclusive."
        )

    freq_analysis = FrequencyAnalysis(
        spectral_centroid_hz=round(centroid_hz, 2),
        spectral_rolloff_hz=round(rolloff_hz, 2),
        spectral_bandwidth_hz=round(bandwidth_hz, 2),
        spectral_flatness=round(flatness, 5),
        dominant_frequency_hz=round(dominant_hz, 2),
        frequency_bands=bands,
        spectrum_envelope=norm_env,
    )
    return freq_analysis, estimated_cutoff, lossy_heuristic


def compute_temporal_analysis(
    mono: np.ndarray,
    sample_rate: int,
    duration: float,
) -> tuple[AudioTemporalAnalysis, float, bool]:
    """Segment-level amplitude tracking, transition monitoring, and spike detection.

    Returns:
        tuple[AudioTemporalAnalysis, estimated_noise_floor_dbfs, has_silence_pauses]
    """
    n_samples = len(mono)
    eff_duration = duration if duration > 0.0 else (n_samples / max(1, sample_rate))
    if n_samples == 0 or eff_duration <= 0.0:
        return (
            AudioTemporalAnalysis(
                total_segments_evaluated=0,
                active_segments_count=0,
                silent_segments_count=0,
                amplitude_spikes_detected=0,
                max_step_delta_db=0.0,
                max_step_delta_timestamp=None,
                segments=[],
                summary="No audio signal available for temporal evaluation.",
            ),
            -96.0,
            False,
        )

    # Determine segment duration: ~1.0s segments, between 4 and 40 segments
    if eff_duration <= 4.0:
        target_count = max(2, int(eff_duration * 2))
    elif eff_duration <= 30.0:
        target_count = max(4, int(eff_duration))
    else:
        target_count = min(40, max(10, int(eff_duration / 2.0)))

    segment_samples = n_samples // target_count
    if segment_samples <= 0:
        segment_samples = n_samples
        target_count = 1

    segments: list[AudioSegmentMetric] = []
    spike_count = 0
    max_step_delta = 0.0
    max_step_timestamp: str | None = None
    prev_rms_dbfs: float | None = None
    all_rms_dbfs: list[float] = []

    for i in range(target_count):
        start_samp = i * segment_samples
        end_samp = (i + 1) * segment_samples if i < target_count - 1 else n_samples
        chunk = mono[start_samp:end_samp]

        start_sec = round((start_samp / n_samples) * eff_duration, 3)
        end_sec = round((end_samp / n_samples) * eff_duration, 3)

        if len(chunk) > 0:
            abs_chunk = np.abs(chunk)
            chunk_peak = float(np.max(abs_chunk))
            chunk_rms = float(np.sqrt(np.mean(chunk**2)))
            peak_dbfs = round(20.0 * math.log10(max(chunk_peak, 1e-9)), 2)
            rms_dbfs = round(20.0 * math.log10(max(chunk_rms, 1e-9)), 2)
        else:
            peak_dbfs = -96.0
            rms_dbfs = -96.0

        all_rms_dbfs.append(rms_dbfs)
        is_silence = rms_dbfs < -60.0

        is_spike = False
        if prev_rms_dbfs is not None:
            delta = abs(rms_dbfs - prev_rms_dbfs)
            # Only evaluate transitions between active segments to avoid flagging speech pauses and onsets
            is_active_transition = not is_silence and prev_rms_dbfs >= -60.0
            if is_active_transition and delta > max_step_delta:
                max_step_delta = delta
                max_step_timestamp = format_duration(start_sec)
            # A step change >= 18 dB between active intervals flags a candidate amplitude discontinuity
            if delta >= 18.0 and is_active_transition:
                is_spike = True
                spike_count += 1

        prev_rms_dbfs = rms_dbfs

        segments.append(
            AudioSegmentMetric(
                segment_index=i,
                start_seconds=start_sec,
                end_seconds=end_sec,
                start_formatted=format_duration(start_sec),
                end_formatted=format_duration(end_sec),
                rms_dbfs=rms_dbfs,
                peak_dbfs=peak_dbfs,
                is_silence=is_silence,
                is_amplitude_spike=is_spike,
            )
        )

    silent_count = sum(1 for s in segments if s.is_silence)
    active_count = len(segments) - silent_count

    # Noise floor interpretation:
    # When silence intervals exist (< -60 dBFS), measure ambient noise floor from the lowest 10th percentile.
    # When no silence intervals exist (continuous speech/music), record lowest 10th percentile as intra-segment minimum.
    sorted_rms = sorted(all_rms_dbfs)
    p10_idx = max(0, int(len(sorted_rms) * 0.10))
    noise_floor_dbfs = round(sorted_rms[p10_idx], 2)
    has_silence_pauses = silent_count > 0

    if has_silence_pauses:
        floor_note = f"Measured ambient noise floor: {noise_floor_dbfs:.1f} dBFS ({silent_count} silent pause(s))."
    else:
        floor_note = f"Intra-segment minimum energy: {noise_floor_dbfs:.1f} dBFS (continuous audio with no silent pauses; ambient noise floor unavailable)."

    summary = (
        f"Temporal continuity evaluated across {len(segments)} segments. "
        f"{active_count} active interval(s), {silent_count} silent interval(s). "
        f"{spike_count} abrupt amplitude discontinuity marker(s) detected "
        f"(max active transition step: {round(max_step_delta, 1)} dB). "
        f"{floor_note}"
    )

    temporal = AudioTemporalAnalysis(
        total_segments_evaluated=len(segments),
        active_segments_count=active_count,
        silent_segments_count=silent_count,
        amplitude_spikes_detected=spike_count,
        max_step_delta_db=round(max_step_delta, 2),
        max_step_delta_timestamp=max_step_timestamp,
        segments=segments,
        summary=summary,
    )
    return temporal, noise_floor_dbfs, has_silence_pauses


def compute_signal_quality(
    multi: np.ndarray,
    channels: int,
    noise_floor_dbfs: float,
    has_silence_pauses: bool,
    waveform: WaveformAnalysis,
    estimated_cutoff: float | None,
    lossy_heuristic: str | None,
) -> SignalQualityIndicators:
    """Evaluate channel correlation, imbalance, and distortion risks."""
    channel_imbalance: float | None = None
    channel_correlation: float | None = None

    if channels >= 2 and multi.shape[1] >= 2 and len(multi) > 10:
        ch0 = multi[:, 0]
        ch1 = multi[:, 1]
        rms0 = float(np.sqrt(np.mean(ch0**2)))
        rms1 = float(np.sqrt(np.mean(ch1**2)))
        db0 = 20.0 * math.log10(max(rms0, 1e-9))
        db1 = 20.0 * math.log10(max(rms1, 1e-9))
        channel_imbalance = round(abs(db0 - db1), 2)

        # Pearson correlation
        std0 = float(np.std(ch0))
        std1 = float(np.std(ch1))
        if std0 > 1e-7 and std1 > 1e-7:
            corr = float(np.corrcoef(ch0, ch1)[0, 1])
            channel_correlation = round(max(-1.0, min(1.0, corr)), 4)
        else:
            channel_correlation = 1.0

    # Distortion risk classification
    if waveform.clipping_percentage >= 0.5 or (waveform.is_clipping_detected and waveform.peak_amplitude >= 1.0):
        distortion_risk = "ELEVATED"
    elif waveform.is_clipping_detected or (waveform.crest_factor_db < 2.5 and waveform.peak_dbfs > -10.0):
        distortion_risk = "MODERATE"
    else:
        distortion_risk = "LOW"

    if has_silence_pauses:
        floor_label = f"Measured acoustic noise floor: {noise_floor_dbfs:.1f} dBFS."
    else:
        floor_label = f"Intra-segment minimum energy: {noise_floor_dbfs:.1f} dBFS (ambient noise floor unavailable due to continuous audio)."

    quality_summary = (
        f"{floor_label} "
        f"Distortion risk assessed as {distortion_risk} "
        f"(crest factor: {waveform.crest_factor_db:.1f} dB, "
        f"clipping: {waveform.clipping_percentage:.3f}%)."
    )
    if channel_imbalance is not None:
        quality_summary += f" Stereo channel delta: {channel_imbalance:.1f} dB."

    return SignalQualityIndicators(
        noise_floor_dbfs=noise_floor_dbfs,
        channel_imbalance_db=channel_imbalance,
        channel_correlation=channel_correlation,
        estimated_high_frequency_cutoff_hz=estimated_cutoff,
        lossy_compression_heuristic=lossy_heuristic,
        distortion_risk=distortion_risk,
        summary=quality_summary,
    )


def analyze_audio_signals(
    file_path: str,
    validated: ValidatedAudio,
    *,
    ffmpeg_bin: str = "ffmpeg",
    timeout_seconds: float = 30.0,
) -> tuple[WaveformAnalysis, FrequencyAnalysis, AudioTemporalAnalysis, SignalQualityIndicators]:
    """Execute complete deterministic audio signal analysis pipeline."""
    multi, mono = decode_audio_pcm(
        file_path,
        validated.channels,
        ffmpeg_bin=ffmpeg_bin,
        timeout_seconds=timeout_seconds,
    )

    waveform, approx_floor = compute_waveform_analysis(mono)
    freq_analysis, cutoff, lossy_stmt = compute_frequency_analysis(mono, validated.sample_rate)
    temporal, noise_floor, has_silence = compute_temporal_analysis(mono, validated.sample_rate, validated.duration)

    # Re-adjust dynamic range:
    # If silence pauses exist, dynamic range reflects peak vs measured noise floor.
    # If continuous audio, dynamic range represents intra-clip dynamic variance.
    if noise_floor > -95.0:
        waveform.dynamic_range_db = round(max(0.0, waveform.peak_dbfs - noise_floor), 2)

    quality = compute_signal_quality(
        multi,
        validated.channels,
        noise_floor,
        has_silence,
        waveform,
        cutoff,
        lossy_stmt,
    )

    return waveform, freq_analysis, temporal, quality
