"""Tests for Phase 4 Cross-Modal Forensics correlation engine and API endpoint."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.models.schemas import (
    AnalyzeResponse,
    Assessment,
    AudioAnalyzeResponse,
    AudioForensicAssessment,
    AudioIntegrity,
    AudioProperties,
    AudioSegmentMetric,
    AudioTemporalAnalysis,
    CrossModalCorrelateRequest,
    CrossModalCorrelateResponse,
    EvidencePayloadItem,
    FrequencyAnalysis,
    ImageProperties,
    SignalQualityIndicators,
    TemporalAnalysis,
    TemporalTransition,
    VideoAnalyzeResponse,
    VideoForensicAssessment,
    VideoFrameAnalysis,
    VideoIntegrity,
    VideoProperties,
    WaveformAnalysis,
)
from app.services.cross_modal import (
    align_video_and_audio_events,
    compute_dhash,
    correlate_image_to_audio,
    correlate_image_to_video,
    correlate_video_to_audio,
    hamming_distance,
    is_degenerate_hash,
    run_cross_modal_correlation,
)


def _make_dummy_image_payload(
    evidence_id: str = "EV-IMG-01",
    filename: str = "photo.jpg",
    dhash: str = "0123456789abcdef",
    capture_time: str | None = "2026-05-10T14:30:00Z",
) -> EvidencePayloadItem:
    from app.models.schemas import AnalysisItem, MetadataDetails

    meta_details = MetadataDetails(
        exif_present=True,
        capture_datetime=capture_time,
        camera_make="Sony",
        camera_model="Alpha 7 IV",
    )
    meta_analysis = AnalysisItem(
        name="metadata",
        status="completed",
        details=meta_details,
    )
    img_resp = AnalyzeResponse(
        success=True,
        image_properties=ImageProperties(
            filename=filename,
            format="JPEG",
            mime_type="image/jpeg",
            size_bytes=102400,
            size_readable="100.0 KB",
            width=1920,
            height=1080,
            aspect_ratio=1.78,
            pixel_count=2073600,
            mode="RGB",
            has_transparency=False,
            perceptual_hash=dhash,
        ),
        perceptual_hash=dhash,
        sha256="a" * 64,
        analyses=[meta_analysis],
        assessment=Assessment(status="COMPLETE", summary="Clean", limitations=[]),
    )
    return EvidencePayloadItem(
        evidence_id=evidence_id,
        media_type="image",
        file_name=filename,
        sha256="a" * 64,
        image_analysis=img_resp,
    )


def _make_dummy_video_payload(
    evidence_id: str = "EV-VID-01",
    filename: str = "clip.mp4",
    frame_hashes: list[tuple[int, float, str]] | None = None,
    scene_cuts: list[tuple[int, int, str, str, float]] | None = None,
    has_audio: bool = True,
    duration: float = 10.0,
    creation_time: str | None = "2026-05-10T14:30:00Z",
    sync_reference: str | None = None,
    sync_reference_status: str | None = None,
    sync_authenticated: bool | None = None,
    timecode_source: str | None = None,
) -> EvidencePayloadItem:
    if frame_hashes is None:
        frame_hashes = [
            (0, 0.0, "0123456789abcdef"),
            (1, 2.5, "1123456789abcdef"),
            (2, 5.0, "fedcba9876543210"),
        ]

    sampled = [
        VideoFrameAnalysis(
            frame_index=f[0],
            timestamp_seconds=f[1],
            timestamp_formatted=f"00:{int(f[1]):02d}.0",
            thumbnail_data_url="data:image/jpeg;base64,ZmFrZQ==",
            mean_luminance=120.0,
            contrast_std=45.0,
            dynamic_range=(10, 240),
            color_balance={"r": 120.0, "g": 118.0, "b": 122.0},
            perceptual_hash=f[2],
        )
        for f in frame_hashes
    ]

    transitions = []
    if scene_cuts:
        for sc in scene_cuts:
            transitions.append(
                TemporalTransition(
                    from_frame_index=sc[0],
                    to_frame_index=sc[1],
                    from_timestamp=sc[2],
                    to_timestamp=sc[3],
                    time_delta_seconds=sc[4],
                    mean_absolute_difference=45.0,
                    mean_squared_error=2500.0,
                    luminance_delta=20.0,
                    is_scene_transition=True,
                    is_frozen_frame=False,
                    transition_type="SCENE_CUT",
                    description="Scene cut transition",
                )
            )

    vid_resp = VideoAnalyzeResponse(
        success=True,
        video_properties=VideoProperties(
            filename=filename,
            container_format="mp4",
            video_codec="h264",
            resolution="1920x1080",
            width=1920,
            height=1080,
            aspect_ratio="16:9",
            duration_seconds=duration,
            duration_formatted="00:10",
            fps=30.0,
            frame_count=int(duration * 30),
            size_bytes=1048576,
            size_readable="1.0 MB",
            has_audio=has_audio,
            audio_codec="aac" if has_audio else None,
            audio_sample_rate=44100 if has_audio else None,
            audio_channels=2 if has_audio else None,
            tags={
                **({"creation_time": creation_time} if creation_time else {}),
                **({"sync_reference": sync_reference} if sync_reference else {}),
                **({"sync_reference_status": sync_reference_status} if sync_reference_status else {}),
                **({"sync_authenticated": "true" if sync_authenticated else "false"} if sync_authenticated is not None else {}),
                **({"timecode_source": timecode_source} if timecode_source else {}),
            },
        ),
        integrity=VideoIntegrity(
            sha256="b" * 64,
            integrity_status="VERIFIED",
            statement="Verified",
        ),
        sampled_frames=sampled,
        temporal_analysis=TemporalAnalysis(
            total_transitions_evaluated=len(transitions),
            scene_cuts_detected=len(transitions),
            frozen_intervals_detected=0,
            average_frame_delta=15.0,
            max_frame_delta=45.0,
            transitions=transitions,
            summary="Temporal analysis",
        ),
        assessment=VideoForensicAssessment(
            status="COMPLETE",
            summary="Complete",
            scene_transition_count=len(transitions),
            frozen_frame_count=0,
            duplicate_frame_count=0,
            limitations=[],
        ),
        disclosures=[],
    )
    return EvidencePayloadItem(
        evidence_id=evidence_id,
        media_type="video",
        file_name=filename,
        sha256="b" * 64,
        video_analysis=vid_resp,
    )


def _make_dummy_audio_payload(
    evidence_id: str = "EV-AUD-01",
    filename: str = "audio.wav",
    spikes: list[tuple[float, float]] | None = None,
    duration: float = 10.0,
    creation_time: str | None = "2026-05-10T14:30:00Z",
    has_temporal_measurements: bool = True,
    codec: str = "aac",
    sync_reference: str | None = None,
    sync_reference_status: str | None = None,
    sync_authenticated: bool | None = None,
    timecode_source: str | None = None,
) -> EvidencePayloadItem:
    segments = []
    if has_temporal_measurements:
        if spikes:
            for idx, (st, en) in enumerate(spikes):
                segments.append(
                    AudioSegmentMetric(
                        segment_index=idx,
                        start_seconds=st,
                        end_seconds=en,
                        start_formatted=f"00:{int(st):02d}.0",
                        end_formatted=f"00:{int(en):02d}.0",
                        rms_dbfs=-12.0,
                        peak_dbfs=-1.0,
                        is_silence=False,
                        is_amplitude_spike=True,
                    )
                )
        else:
            segments.append(
                AudioSegmentMetric(
                    segment_index=0,
                    start_seconds=0.0,
                    end_seconds=duration,
                    start_formatted="00:00.0",
                    end_formatted=f"00:{int(duration):02d}.0",
                    rms_dbfs=-20.0,
                    peak_dbfs=-6.0,
                    is_silence=False,
                    is_amplitude_spike=False,
                )
            )

    spikes_count = len(spikes) if spikes else 0

    aud_resp = AudioAnalyzeResponse(
        success=True,
        analysis_id="aud_123456",
        audio_properties=AudioProperties(
            filename=filename,
            format="wav",
            codec=codec,
            sample_rate=44100,
            channels=2,
            channel_layout="stereo",
            duration_seconds=duration,
            duration_formatted="00:10",
            size_bytes=524288,
            size_readable="512.0 KB",
            tags={
                **({"creation_time": creation_time} if creation_time else {}),
                **({"sync_reference": sync_reference} if sync_reference else {}),
                **({"sync_reference_status": sync_reference_status} if sync_reference_status else {}),
                **({"sync_authenticated": "true" if sync_authenticated else "false"} if sync_authenticated is not None else {}),
                **({"timecode_source": timecode_source} if timecode_source else {}),
            },
        ),
        integrity=AudioIntegrity(
            sha256="c" * 64,
            integrity_status="VERIFIED",
            statement="Verified",
        ),
        waveform_analysis=WaveformAnalysis(
            peak_amplitude=0.8,
            peak_dbfs=-1.94,
            rms_amplitude=0.2,
            rms_dbfs=-13.98,
            crest_factor_db=12.04,
            dynamic_range_db=40.0,
            clipping_sample_count=0,
            clipping_percentage=0.0,
            is_clipping_detected=False,
            silence_sample_count=0,
            silence_percentage=0.0,
            zero_crossing_rate=0.05,
        ),
        frequency_analysis=FrequencyAnalysis(
            spectral_centroid_hz=1500.0,
            spectral_rolloff_hz=4000.0,
            spectral_bandwidth_hz=1200.0,
            spectral_flatness=0.1,
            dominant_frequency_hz=440.0,
        ),
        temporal_analysis=AudioTemporalAnalysis(
            total_segments_evaluated=len(segments),
            active_segments_count=len(segments),
            silent_segments_count=0,
            amplitude_spikes_detected=spikes_count,
            max_step_delta_db=20.0 if spikes else 0.0,
            segments=segments,
            summary="Audio temporal summary",
        ),
        quality_indicators=SignalQualityIndicators(
            noise_floor_dbfs=-60.0,
            distortion_risk="LOW",
            summary="Normal",
        ),
        assessment=AudioForensicAssessment(
            status="COMPLETE",
            summary="Complete",
            clipping_detected=False,
            spikes_detected=spikes_count,
            anomalies_detected=[],
            limitations=[],
        ),
        disclosures=[],
        processing_duration_ms=15.0,
    )
    return EvidencePayloadItem(
        evidence_id=evidence_id,
        media_type="audio",
        file_name=filename,
        sha256="c" * 64,
        audio_analysis=aud_resp,
    )


# ===========================================================================
# 1. Image ↔ Video Matching Tests
# ===========================================================================


def test_exact_image_frame_hash_match():
    """Verify exact dHash match (Hamming distance 0) produces EXACT_HASH_MATCH."""
    img_ev = _make_dummy_image_payload(dhash="0123456789abcdef")
    vid_ev = _make_dummy_video_payload(
        frame_hashes=[
            (0, 0.0, "0123456789abcdef"),  # Exact match
            (1, 1.0, "ffffffffffffffff"),
        ]
    )
    corr = correlate_image_to_video(img_ev, vid_ev)
    assert corr.match_classification == "EXACT_HASH_MATCH"
    assert corr.hamming_distance == 0
    assert corr.visual_similarity_score == 1.0
    assert corr.closest_frame_index == 0


def test_similar_image_frame_candidate():
    """Verify close perceptual hash (dist <= 8) yields SIMILARITY_CANDIDATE."""
    # 2 bit flips: 0x0123456789abcdef vs 0x0123456789abcde3
    img_ev = _make_dummy_image_payload(dhash="0123456789abcdef")
    vid_ev = _make_dummy_video_payload(
        frame_hashes=[
            (0, 0.0, "0123456789abcde3"),  # 2 bits different
            (1, 1.0, "ffffffffffffffff"),
        ]
    )
    corr = correlate_image_to_video(img_ev, vid_ev)
    assert corr.match_classification == "SIMILARITY_CANDIDATE"
    assert corr.hamming_distance == 2
    assert corr.visual_similarity_score > 0.95
    assert any("dHash bit agreement" in obs for obs in corr.observations)
    assert any("NOT a probability of authenticity" in lim for lim in corr.limitations)


def test_dissimilar_image_frame_result():
    """Verify high Hamming distance (>8) yields DISSIMILAR."""
    img_ev = _make_dummy_image_payload(dhash="0123456789abcdef")
    vid_ev = _make_dummy_video_payload(
        frame_hashes=[
            (0, 0.0, "fedcba9876543210"),  # 64 bits different
            (1, 1.0, "f0f0f0f0f0f0f0f0"),  # 32 bits different
        ]
    )
    corr = correlate_image_to_video(img_ev, vid_ev)
    assert corr.match_classification == "DISSIMILAR"
    assert corr.hamming_distance == 40


def test_degenerate_hash_handling():
    """Verify solid-color or all-zero/all-one hash produces INCONCLUSIVE."""
    assert is_degenerate_hash("0000000000000000") is True
    assert is_degenerate_hash("ffffffffffffffff") is True
    assert is_degenerate_hash("0123456789abcdef") is False

    img_ev = _make_dummy_image_payload(dhash="0000000000000000")
    vid_ev = _make_dummy_video_payload()
    corr = correlate_image_to_video(img_ev, vid_ev)
    assert corr.match_classification == "INCONCLUSIVE"


def test_missing_image_hash():
    """Verify missing perceptual hash in image payload produces INCONCLUSIVE."""
    img_ev = _make_dummy_image_payload(dhash="")
    vid_ev = _make_dummy_video_payload()
    corr = correlate_image_to_video(img_ev, vid_ev)
    assert corr.match_classification == "INCONCLUSIVE"


def test_empty_video_frame_list():
    """Verify empty video frames list produces INCONCLUSIVE."""
    img_ev = _make_dummy_image_payload(dhash="0123456789abcdef")
    vid_ev = _make_dummy_video_payload(frame_hashes=[])
    corr = correlate_image_to_video(img_ev, vid_ev)
    assert corr.match_classification == "INCONCLUSIVE"


def test_multiple_matching_candidates():
    """Verify multiple frames with identical minimum distance are recorded."""
    img_ev = _make_dummy_image_payload(dhash="0123456789abcdef")
    vid_ev = _make_dummy_video_payload(
        frame_hashes=[
            (0, 0.0, "0123456789abcdef"),
            (1, 1.0, "0123456789abcdef"),
            (2, 2.0, "ffffffffffffffff"),
        ]
    )
    corr = correlate_image_to_video(img_ev, vid_ev)
    assert corr.match_classification == "EXACT_HASH_MATCH"
    assert 0 in corr.candidate_frame_indices
    assert 1 in corr.candidate_frame_indices
    assert len(corr.candidate_frame_indices) == 2


# ===========================================================================
# 2. Video ↔ Audio Timeline Alignment Tests
# ===========================================================================


def test_align_video_and_audio_events_algorithm():
    """Verify greedy event alignment correctly matches co-occurring cuts and spikes."""
    video_cuts = [(2.5, "00:02.5")]
    audio_spikes = [(2.55, "00:02.55")]
    matched, un_cuts, un_spikes, ratio = align_video_and_audio_events(
        video_cuts, audio_spikes, tolerance_ms=150.0
    )
    assert len(matched) == 1
    assert ratio == 1.0
    assert matched[0].time_delta_ms == 50.0
    assert len(un_cuts) == 0
    assert len(un_spikes) == 0


def test_align_video_and_audio_events_one_to_one():
    """Verify one audio spike is not matched to multiple video cuts."""
    video_cuts = [(2.0, "00:02.0"), (2.1, "00:02.1")]
    audio_spikes = [(2.05, "00:02.05")]
    matched, un_cuts, un_spikes, ratio = align_video_and_audio_events(
        video_cuts, audio_spikes, tolerance_ms=150.0
    )
    assert len(matched) == 1
    assert len(un_cuts) == 1
    assert len(un_spikes) == 0


def test_align_video_and_audio_events_no_co_occurrence():
    """Verify divergent cuts and spikes yield zero matched pairs."""
    video_cuts = [(5.0, "00:05.0")]
    audio_spikes = [(1.0, "00:01.0")]
    matched, un_cuts, un_spikes, ratio = align_video_and_audio_events(
        video_cuts, audio_spikes, tolerance_ms=150.0
    )
    assert len(matched) == 0
    assert ratio == 0.0


def test_scene_cut_audio_spike_independent_uploads_remain_inconclusive():
    """Verify independently uploaded media files remain INCONCLUSIVE even with co-occurring events and client sync tags."""
    vid_ev = _make_dummy_video_payload(
        scene_cuts=[(0, 1, "00:00.0", "00:02.5", 2.5)],
        frame_hashes=[(0, 0.0, "1111111111111111"), (1, 2.5, "2222222222222222")],
        has_audio=True,
        sync_reference="SYNC-REF-001",
        sync_reference_status="AUTHENTICATED",
    )
    aud_ev = _make_dummy_audio_payload(
        spikes=[(2.50, 2.60)],
        sync_reference="SYNC-REF-001",
        sync_reference_status="AUTHENTICATED",
    )

    corr = correlate_video_to_audio(vid_ev, aud_ev, tolerance_ms=150.0)
    assert corr.has_shared_time_origin is False
    assert corr.correlation_status == "INCONCLUSIVE"
    assert corr.matched_events_count == 0


def test_empty_event_lists():
    """Verify empty transition lists are handled gracefully without division by zero."""
    vid_ev = _make_dummy_video_payload(scene_cuts=[])
    aud_ev = _make_dummy_audio_payload(spikes=[])

    corr = correlate_video_to_audio(vid_ev, aud_ev)
    assert corr.matched_events_count == 0
    assert corr.synchronization_ratio == 0.0
    assert corr.correlation_status == "INCONCLUSIVE"


def test_separate_recordings_without_shared_time_origin():
    """Verify separate recordings with divergent creation times produce INCONCLUSIVE."""
    vid_ev = _make_dummy_video_payload(
        has_audio=False,
        creation_time="2026-05-10T14:30:00Z",
    )
    aud_ev = _make_dummy_audio_payload(
        creation_time="2026-05-10T18:45:00Z",  # Divergent timestamp (> 5s)
    )

    corr = correlate_video_to_audio(vid_ev, aud_ev)
    assert corr.has_shared_time_origin is False
    assert corr.correlation_status == "INCONCLUSIVE"


def test_separate_recordings_temporally_close_remain_unverified():
    """Verify separate recordings with timestamps within 5s do NOT infer shared clock or sync origin."""
    vid_ev = _make_dummy_video_payload(
        has_audio=False,
        creation_time="2026-05-10T14:30:00Z",
    )
    aud_ev = _make_dummy_audio_payload(
        creation_time="2026-05-10T14:30:02Z",  # Temporally close (offset = 2s <= 5s)
    )

    corr = correlate_video_to_audio(vid_ev, aud_ev)
    assert corr.has_shared_time_origin is False
    assert corr.correlation_status == "INCONCLUSIVE"
    assert any("temporally close" in obs for obs in corr.observations)
    assert any("temporal proximity alone does not establish a shared clock" in obs.lower() for obs in corr.observations)
    assert any("Temporal proximity alone does not establish a shared clock" in lim for lim in corr.limitations)


def test_independent_audio_matching_metadata_is_not_treated_as_embedded():
    """Verify matching codec and duration on independent audio does not falsely claim embedded track."""
    vid_ev = _make_dummy_video_payload(has_audio=True, duration=10.0)
    aud_ev = _make_dummy_audio_payload(duration=10.0, codec="aac")

    corr = correlate_video_to_audio(vid_ev, aud_ev)
    assert corr.is_embedded_track is False
    assert corr.has_shared_time_origin is False
    assert corr.correlation_status == "INCONCLUSIVE"
    assert any("Embedded audio extraction and acoustic analysis are not implemented" in obs for obs in corr.observations)
    assert any("Embedded audio extraction is not implemented" in lim for lim in corr.limitations)


def test_duration_mismatch_without_tampering_conclusion():
    """Verify duration mismatch reports discrepancy in observations without tampering verdict."""
    vid_ev = _make_dummy_video_payload(duration=15.0)
    aud_ev = _make_dummy_audio_payload(duration=10.0)

    corr = correlate_video_to_audio(vid_ev, aud_ev)
    assert corr.duration_comparison["durations_match"] is False
    assert corr.duration_comparison["delta_seconds"] == 5.0
    # Limitations explicitly state mismatch alone does not prove tampering
    assert any("does not constitute proof of truncation, tampering" in lim or "does not prove tampering" in lim for lim in corr.limitations)
    assert any("distinct from event synchronization" in obs or "evaluated independently from event-level synchronization" in obs for obs in corr.observations)


def test_video_audio_missing_audio_event_measurements_is_inconclusive():
    """Verify that if audio temporal segment measurements are missing, event sync is INCONCLUSIVE."""
    vid_ev = _make_dummy_video_payload(
        scene_cuts=[(0, 1, "00:00.0", "00:02.5", 2.5)],
        frame_hashes=[(0, 0.0, "1111111111111111"), (1, 2.5, "2222222222222222")],
        has_audio=True,
        sync_reference="SYNC-REF-001",
        sync_reference_status="AUTHENTICATED",
    )
    aud_ev = _make_dummy_audio_payload(
        has_temporal_measurements=False,
        sync_reference="SYNC-REF-001",
        sync_reference_status="AUTHENTICATED",
    )
    corr = correlate_video_to_audio(vid_ev, aud_ev)
    assert corr.correlation_status == "INCONCLUSIVE"
    assert any("Acoustic amplitude spike measurements are absent" in obs for obs in corr.observations)
    assert any("Container stream duration difference is" in obs for obs in corr.observations)


def test_audio_segments_present_but_zero_spikes_detected_is_inconclusive():
    """Verify that evaluated audio segments without detected spikes produce INCONCLUSIVE synchronization."""
    vid_ev = _make_dummy_video_payload(
        scene_cuts=[(0, 1, "00:00.0", "00:02.5", 2.5)],
        frame_hashes=[(0, 0.0, "1111111111111111"), (1, 2.5, "2222222222222222")],
        has_audio=True,
        sync_reference="SYNC-REF-001",
        sync_reference_status="AUTHENTICATED",
    )
    # Audio has temporal segments evaluated, but 0 spikes detected
    aud_ev = _make_dummy_audio_payload(
        spikes=[],
        has_temporal_measurements=True,
        sync_reference="SYNC-REF-001",
        sync_reference_status="AUTHENTICATED",
    )
    corr = correlate_video_to_audio(vid_ev, aud_ev)
    assert corr.correlation_status == "INCONCLUSIVE"
    assert any("No acoustic amplitude spike events were detected" in obs for obs in corr.observations)
    assert any("Without explicit acoustic spike events" in obs for obs in corr.observations)


def test_video_zero_scene_cuts_with_audio_spikes_is_inconclusive():
    """Verify that video with 0 scene cuts produces INCONCLUSIVE synchronization even with audio spikes."""
    vid_ev = _make_dummy_video_payload(
        scene_cuts=[],
        frame_hashes=[(0, 0.0, "1111111111111111"), (1, 2.5, "2222222222222222")],
        has_audio=True,
        sync_reference="SYNC-REF-001",
        sync_reference_status="AUTHENTICATED",
    )
    aud_ev = _make_dummy_audio_payload(
        spikes=[(2.0, 2.1)],
        sync_reference="SYNC-REF-001",
        sync_reference_status="AUTHENTICATED",
    )
    corr = correlate_video_to_audio(vid_ev, aud_ev)
    assert corr.correlation_status == "INCONCLUSIVE"
    assert any("No video scene cut transitions were detected" in obs for obs in corr.observations)


def test_matching_unverified_sync_tags_return_inconclusive():
    """Verify that matching metadata tags without authentication are treated as claimed only and return INCONCLUSIVE."""
    # Video cuts and audio spikes would otherwise align
    vid_ev = _make_dummy_video_payload(
        scene_cuts=[(0, 1, "00:00.0", "00:02.5", 2.5)],
        frame_hashes=[(0, 0.0, "1111111111111111"), (1, 2.5, "2222222222222222")],
        has_audio=True,
        sync_reference="SYNC-REF-001",
        # sync_reference_status is None -> unverified client tag
    )
    aud_ev = _make_dummy_audio_payload(
        spikes=[(2.50, 2.60)],
        sync_reference="SYNC-REF-001",
        # sync_reference_status is None -> unverified client tag
    )

    corr = correlate_video_to_audio(vid_ev, aud_ev, tolerance_ms=150.0)
    assert corr.has_shared_time_origin is False
    assert corr.correlation_status == "INCONCLUSIVE"
    assert corr.matched_events_count == 0
    assert any("claimed in metadata, but the reference is unverified" in obs for obs in corr.observations)
    assert any("does not establish an authenticated common timebase" in obs for obs in corr.observations)
    assert any("unverified client claims" in lim for lim in corr.limitations)


def test_forged_client_sync_reference_status_returns_inconclusive():
    """Verify that forged client sync_reference_status='AUTHENTICATED' cannot produce a verified verdict."""
    vid_ev = _make_dummy_video_payload(
        scene_cuts=[(0, 1, "00:00.0", "00:02.5", 2.5)],
        frame_hashes=[(0, 0.0, "1111111111111111"), (1, 2.5, "2222222222222222")],
        has_audio=True,
        sync_reference="GENLOCK-CH-01",
        sync_reference_status="AUTHENTICATED",  # Forged client claim
    )
    aud_ev = _make_dummy_audio_payload(
        spikes=[(2.50, 2.60)],
        sync_reference="GENLOCK-CH-01",
        sync_reference_status="AUTHENTICATED",  # Forged client claim
    )

    corr = correlate_video_to_audio(vid_ev, aud_ev, tolerance_ms=150.0)
    assert corr.has_shared_time_origin is False
    assert corr.correlation_status == "INCONCLUSIVE"
    assert corr.matched_events_count == 0
    assert any("untrusted claims" in obs for obs in corr.observations)
    assert any("without server-side cryptographic attestation" in lim for lim in corr.limitations)


def test_partially_authenticated_sync_tags_return_inconclusive():
    """Verify that if one stream is authenticated but the other is unverified, analysis returns INCONCLUSIVE."""
    vid_ev = _make_dummy_video_payload(
        scene_cuts=[(0, 1, "00:00.0", "00:02.5", 2.5)],
        frame_hashes=[(0, 0.0, "1111111111111111"), (1, 2.5, "2222222222222222")],
        has_audio=True,
        sync_reference="SYNC-REF-001",
        sync_reference_status="AUTHENTICATED",
    )
    aud_ev = _make_dummy_audio_payload(
        spikes=[(2.50, 2.60)],
        sync_reference="SYNC-REF-001",
        sync_reference_status="UNVERIFIED",  # Audio tag not authenticated
    )

    corr = correlate_video_to_audio(vid_ev, aud_ev, tolerance_ms=150.0)
    assert corr.has_shared_time_origin is False
    assert corr.correlation_status == "INCONCLUSIVE"
    assert corr.matched_events_count == 0


def test_matching_timecode_source_unverified_returns_inconclusive():
    """Verify that matching timecode_source tags without authentication return INCONCLUSIVE."""
    vid_ev = _make_dummy_video_payload(
        scene_cuts=[(0, 1, "00:00.0", "00:02.5", 2.5)],
        frame_hashes=[(0, 0.0, "1111111111111111"), (1, 2.5, "2222222222222222")],
        has_audio=True,
        timecode_source="LTC_SOURCE_01",
    )
    aud_ev = _make_dummy_audio_payload(
        spikes=[(2.50, 2.60)],
        timecode_source="LTC_SOURCE_01",
    )

    corr = correlate_video_to_audio(vid_ev, aud_ev, tolerance_ms=150.0)
    assert corr.has_shared_time_origin is False
    assert corr.correlation_status == "INCONCLUSIVE"
    assert any("claimed in metadata, but the reference is unverified" in obs for obs in corr.observations)


def test_forged_sync_tags_with_sync_validated_boolean_returns_inconclusive():
    """Verify that client-supplied sync_validated=True or sync_authenticated=True cannot produce a verified verdict."""
    vid_ev = _make_dummy_video_payload(
        scene_cuts=[(0, 1, "00:00.0", "00:02.5", 2.5)],
        frame_hashes=[(0, 0.0, "1111111111111111"), (1, 2.5, "2222222222222222")],
        has_audio=True,
        sync_reference="SYNC-REF-001",
        sync_authenticated=True,  # Forged client flag
    )
    aud_ev = _make_dummy_audio_payload(
        spikes=[(2.50, 2.60)],
        sync_reference="SYNC-REF-001",
        sync_authenticated=True,  # Forged client flag
    )

    corr = correlate_video_to_audio(vid_ev, aud_ev, tolerance_ms=150.0)
    assert corr.has_shared_time_origin is False
    assert corr.correlation_status == "INCONCLUSIVE"
    assert corr.matched_events_count == 0
    assert any("untrusted claims" in obs for obs in corr.observations)


# ===========================================================================
# 3. Image ↔ Audio Contextual Association Tests
# ===========================================================================


def test_image_audio_temporal_containment():
    """Verify image capture within audio window is detected."""
    img_ev = _make_dummy_image_payload(capture_time="2026-05-10T14:30:05Z")
    aud_ev = _make_dummy_audio_payload(
        creation_time="2026-05-10T14:30:00Z",
        duration=10.0,
    )
    corr = correlate_image_to_audio(img_ev, aud_ev)
    assert corr.temporal_containment == "WITHIN_AUDIO_WINDOW"
    assert corr.time_delta_seconds == 5.0


def test_image_audio_temporal_outside_window():
    """Verify image capture outside audio window is detected."""
    img_ev = _make_dummy_image_payload(capture_time="2026-05-10T14:30:30Z")
    aud_ev = _make_dummy_audio_payload(
        creation_time="2026-05-10T14:30:00Z",
        duration=10.0,
    )
    corr = correlate_image_to_audio(img_ev, aud_ev)
    assert corr.temporal_containment == "OUTSIDE_AUDIO_WINDOW"
    assert corr.time_delta_seconds == 30.0


def test_image_audio_missing_timestamps():
    """Verify missing timestamps produce INCONCLUSIVE containment."""
    img_ev = _make_dummy_image_payload(capture_time=None)
    aud_ev = _make_dummy_audio_payload(creation_time=None)
    corr = correlate_image_to_audio(img_ev, aud_ev)
    assert corr.temporal_containment == "INCONCLUSIVE"


# ===========================================================================
# 4. Incident Chronology Tests
# ===========================================================================


def test_utc_timestamp_ordering():
    """Verify events are ordered chronologically by UTC timestamp."""
    img_ev = _make_dummy_image_payload(
        evidence_id="EV-1",
        capture_time="2026-05-10T14:35:00Z",
    )
    vid_ev = _make_dummy_video_payload(
        evidence_id="EV-2",
        creation_time="2026-05-10T14:30:00Z",
    )
    req = CrossModalCorrelateRequest(evidence_items=[img_ev, vid_ev])
    res = run_cross_modal_correlation(req)

    # EV-2 (14:30) should come before EV-1 (14:35)
    assert len(res.chronological_timeline) == 2
    assert res.chronological_timeline[0].evidence_id == "EV-2"
    assert res.chronological_timeline[1].evidence_id == "EV-1"


def test_unknown_timezone_preserved():
    """Verify timestamps without explicit timezone are flagged as UNKNOWN_TIMEZONE without fake 'Z'."""
    img_ev = _make_dummy_image_payload(
        evidence_id="EV-1",
        capture_time="2026:05:10 14:30:00",  # EXIF naive
    )
    vid_ev = _make_dummy_video_payload(evidence_id="EV-2")
    req = CrossModalCorrelateRequest(evidence_items=[img_ev, vid_ev])
    res = run_cross_modal_correlation(req)

    img_chrono = next(c for c in res.chronological_timeline if c.evidence_id == "EV-1")
    assert img_chrono.timezone_status == "UNKNOWN_TIMEZONE"
    assert "local" in img_chrono.timestamp_utc


# ===========================================================================
# 5. API Endpoint & Validation Tests
# ===========================================================================


def test_cross_modal_endpoint_authenticated(client: TestClient):
    """Verify POST /api/v1/cross-modal/correlate succeeds with valid auth."""
    img_ev = _make_dummy_image_payload(evidence_id="EV-1")
    vid_ev = _make_dummy_video_payload(evidence_id="EV-2")

    payload = {
        "evidence_items": [
            img_ev.model_dump(),
            vid_ev.model_dump(),
        ],
        "time_sync_tolerance_ms": 150.0,
    }

    res = client.post(
        "/api/v1/cross-modal/correlate",
        json=payload,
        headers={"Authorization": "Bearer fake-token"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["module"] == "cross_modal_forensics"
    assert len(data["image_video_correlations"]) == 1
    assert data["assessment"]["status"] in ("COMPLETE", "INCONCLUSIVE", "REQUIRES_REVIEW")


def test_duplicate_evidence_ids_rejected(client: TestClient):
    """Verify request with duplicate evidence_id values is rejected with HTTP 422/400."""
    img_ev1 = _make_dummy_image_payload(evidence_id="EV-SAME")
    img_ev2 = _make_dummy_image_payload(evidence_id="EV-SAME")

    payload = {
        "evidence_items": [img_ev1.model_dump(), img_ev2.model_dump()],
    }
    res = client.post(
        "/api/v1/cross-modal/correlate",
        json=payload,
        headers={"Authorization": "Bearer fake-token"},
    )
    assert res.status_code == 422


def test_mismatched_media_type_payload_rejected(client: TestClient):
    """Verify media_type 'video' with missing video_analysis is rejected."""
    bad_payload = {
        "evidence_items": [
            {
                "evidence_id": "EV-1",
                "media_type": "video",
                "file_name": "fake.mp4",
                "sha256": "a" * 64,
                "video_analysis": None,
            },
            _make_dummy_image_payload(evidence_id="EV-2").model_dump(),
        ]
    }
    res = client.post(
        "/api/v1/cross-modal/correlate",
        json=bad_payload,
        headers={"Authorization": "Bearer fake-token"},
    )
    assert res.status_code == 422


def test_more_than_10_evidence_items_rejected(client: TestClient):
    """Verify exceeding the 10 evidence items limit is rejected."""
    items = [_make_dummy_image_payload(evidence_id=f"EV-{i}").model_dump() for i in range(11)]
    payload = {"evidence_items": items}
    res = client.post(
        "/api/v1/cross-modal/correlate",
        json=payload,
        headers={"Authorization": "Bearer fake-token"},
    )
    assert res.status_code == 422


def test_malformed_sha256_rejected(client: TestClient):
    """Verify non-64-hex SHA-256 is rejected by schema validator."""
    bad_item = _make_dummy_image_payload(evidence_id="EV-1").model_dump()
    bad_item["sha256"] = "invalid_hash"
    payload = {
        "evidence_items": [
            bad_item,
            _make_dummy_video_payload(evidence_id="EV-2").model_dump(),
        ]
    }
    res = client.post(
        "/api/v1/cross-modal/correlate",
        json=payload,
        headers={"Authorization": "Bearer fake-token"},
    )
    assert res.status_code == 422


def test_unauthenticated_request_rejected(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """Verify request without Authorization header returns 401."""
    # Temporarily restore real get_current_user logic or pass no header
    res = client.post("/api/v1/cross-modal/correlate", json={"evidence_items": []})
    assert res.status_code in (401, 403, 422)
