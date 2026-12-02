"""Pydantic response models for the TruthLens API contract."""

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class HealthResponse(BaseModel):
    """Health check payload."""

    application: str
    status: Literal["healthy"]
    version: str


class ReadinessResponse(BaseModel):
    """Public readiness that does not overstate live Firebase verification."""

    status: Literal["partial"]
    process_status: Literal["healthy"]
    analysis_status: Literal["available"]
    authentication_status: Literal["configured_unverified"]
    protected_analysis_ready: Literal[False]


class ImageProperties(BaseModel):
    """Validated image identity and basic properties."""

    filename: str | None = None
    format: str
    mime_type: str
    size_bytes: int = Field(ge=0)
    size_readable: str
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    aspect_ratio: float = Field(gt=0)
    pixel_count: int = Field(gt=0)
    mode: str
    has_transparency: bool
    perceptual_hash: str | None = None


class MetadataDetails(BaseModel):
    """Structured EXIF / metadata details.

    Exact GPS coordinates are intentionally omitted for privacy.
    """

    exif_present: bool
    camera_make: str | None = None
    camera_model: str | None = None
    lens: str | None = None
    orientation: int | str | None = None
    capture_datetime: str | None = None
    digitized_datetime: str | None = None
    color_space: str | None = None
    exif_version: str | None = None
    software: str | None = None
    gps_present: bool = False
    gps_fields_present: list[str] = Field(default_factory=list)
    fields_found: list[str] = Field(default_factory=list)
    fields_missing: list[str] = Field(default_factory=list)
    parse_errors: list[str] = Field(default_factory=list)
    format_notes: str | None = None


class RegionalMetric(BaseModel):
    """Regional error metrics for a grid tile."""

    region_id: str
    row: int
    col: int
    x: int
    y: int
    width: int
    height: int
    mean_difference: float
    variance: float
    max_difference: float


class RegionalNoiseMetric(BaseModel):
    """Regional noise residual metrics for a grid tile."""

    region_id: str
    row: int
    col: int
    x: int
    y: int
    width: int
    height: int
    mean_difference: float
    std: float
    max_difference: float


class ELADetails(BaseModel):
    """Structured Error Level Analysis (ELA) details."""

    recompression_quality: int
    scale_factor: float
    mean_difference: float
    median_difference: float
    max_difference: float
    p95_difference: float
    p99_difference: float
    threshold_percentages: dict[str, float] = Field(default_factory=dict)
    channel_means: dict[str, float] = Field(default_factory=dict)
    channel_maxes: dict[str, float] = Field(default_factory=dict)
    regional_metrics: list[RegionalMetric] = Field(default_factory=list)
    regional_summary: dict[str, float] = Field(default_factory=dict)
    difference_image_data_url: str | None = None


class NoiseDetails(BaseModel):
    """Structured Noise Residual Analysis details."""

    smoothing_sigma: float
    residual_mean: float
    residual_std: float
    mean_absolute_residual: float
    median_absolute_residual: float
    max_absolute_residual: float
    p95_absolute_residual: float
    p99_absolute_residual: float
    channel_residual_means: dict[str, float] = Field(default_factory=dict)
    channel_residual_stds: dict[str, float] = Field(default_factory=dict)
    channel_mean_absolute_residuals: dict[str, float] = Field(default_factory=dict)
    regional_metrics: list[RegionalNoiseMetric] = Field(default_factory=list)
    regional_summary: dict[str, float] = Field(default_factory=dict)
    visualization_data_url: str | None = None


class FrequencyDetails(BaseModel):
    """Structured 2D Fast Fourier Transform (FFT) frequency analysis details."""

    analysis_width: int
    analysis_height: int
    original_width: int
    original_height: int
    is_downsampled: bool
    window_function: str = "hann"
    total_non_dc_power: float
    low_frequency_power: float
    mid_frequency_power: float
    high_frequency_power: float
    low_frequency_energy_pct: float
    mid_frequency_energy_pct: float
    high_frequency_energy_pct: float
    spectral_centroid: float
    spectral_entropy: float
    band_boundaries: dict[str, list[float]] = Field(default_factory=dict)
    visualization_data_url: str | None = None


class RegionalAnomalyItem(BaseModel):
    """Regional characteristics and statistical deviation metrics for a grid tile."""

    region_id: str
    row: int
    col: int
    x: int
    y: int
    width: int
    height: int
    mean_luminance: float
    std_luminance: float
    min_luminance: float
    max_luminance: float
    mean_gradient: float
    std_gradient: float
    edge_density: float
    noise_residual_std: float | None = None
    noise_mean_abs: float | None = None
    ela_mean: float | None = None
    ela_variance: float | None = None
    regional_fft_high_freq_ratio: float | None = None
    deviation_score: float
    neighbor_deviation: float
    z_scores: dict[str, float] = Field(default_factory=dict)
    observation: str


class RegionalAnomalyDetails(BaseModel):
    """Structured Regional Anomaly Analysis details."""

    grid_rows: int = 4
    grid_cols: int = 4
    total_regions: int = 16
    analyzed_features: list[str] = Field(default_factory=list)
    active_modules_used: list[str] = Field(default_factory=list)
    max_deviation_score: float
    mean_deviation_score: float
    highest_deviation_region_id: str | None = None
    regional_anomalies: list[RegionalAnomalyItem] = Field(default_factory=list)
    regional_summary: dict[str, float] = Field(default_factory=dict)
    visualization_data_url: str | None = None


class EvidenceSummary(BaseModel):
    """High-level evidence synthesis summary."""

    relationship: Literal[
        "converging_observations",
        "isolated_observation",
        "mixed_observations",
        "insufficient_evidence",
        "no_notable_variation",
    ]
    domains_available: int
    domains_with_observations: int
    primary_contributing_domains: list[str] = Field(default_factory=list)
    synthesis_statement: str


class EvidenceDomainItem(BaseModel):
    """Domain-level evidence aggregation entry."""

    domain_id: str
    domain_name: str
    status: Literal["available", "unavailable", "failed", "insufficient_data"]
    has_notable_variation: bool
    summary: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    observations: list[str] = Field(default_factory=list)


class KeyObservation(BaseModel):
    """Structured, human-readable forensic observation backed by metrics."""

    observation_id: str
    title: str
    description: str
    relevant_domains: list[str] = Field(default_factory=list)
    supporting_metrics: dict[str, Any] = Field(default_factory=dict)
    region_ids: list[str] = Field(default_factory=list)
    neutral_interpretation: str
    limitations: list[str] = Field(default_factory=list)


class CrossDomainRelationship(BaseModel):
    """Relationship between multiple evidence domains."""

    domains: list[str] = Field(default_factory=list)
    relationship_type: Literal["converging", "diverging", "independent", "isolated"]
    description: str
    supporting_evidence: list[str] = Field(default_factory=list)


class RegionalSynthesisTile(BaseModel):
    """Multi-domain synthesis for an individual spatial grid tile."""

    region_id: str
    row: int
    col: int
    variation_level: Literal["low", "typical", "elevated", "divergent"]
    contributing_domains: list[str] = Field(default_factory=list)
    domain_count_with_variation: int = 0
    is_multi_domain_variation: bool = False
    neighbor_contrast: Literal["consistent", "moderate", "sharp"]
    summary: str


class RegionalSynthesis(BaseModel):
    """Spatial synthesis across all grid tiles."""

    grid_rows: int = 4
    grid_cols: int = 4
    total_regions: int = 16
    elevated_regions: list[str] = Field(default_factory=list)
    low_variation_regions: list[str] = Field(default_factory=list)
    multi_domain_regions: list[str] = Field(default_factory=list)
    single_domain_regions: list[str] = Field(default_factory=list)
    tiles: list[RegionalSynthesisTile] = Field(default_factory=list)
    summary: str


class MethodologyInfo(BaseModel):
    """Documented rules, thresholds, and policies used in evidence aggregation."""

    version: str = "3.0"
    correlated_feature_policy: str
    aggregation_approach: str
    disclaimer: str


class SynthesisDetails(BaseModel):
    """Structured Evidence Aggregation & Synthesis details (Phase 3)."""

    evidence_summary: EvidenceSummary
    domains: list[EvidenceDomainItem] = Field(default_factory=list)
    cross_domain_relationships: list[CrossDomainRelationship] = Field(default_factory=list)
    key_observations: list[KeyObservation] = Field(default_factory=list)
    regional_synthesis: RegionalSynthesis
    limitations: list[str] = Field(default_factory=list)
    methodology: MethodologyInfo


class AnalysisItem(BaseModel):
    """A single forensic analysis entry.

    Fake or fabricated findings must never appear here.
    """

    name: str
    status: Literal[
        "ok",
        "completed",
        "skipped",
        "failed",
        "unavailable",
        "not_implemented",
    ]
    observations: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    details: (
        MetadataDetails
        | ELADetails
        | NoiseDetails
        | FrequencyDetails
        | RegionalAnomalyDetails
        | SynthesisDetails
        | dict[str, Any]
        | None
    ) = None


class Assessment(BaseModel):
    """High-level assessment synthesizing findings across all modules."""

    status: Literal["INCOMPLETE", "INCONCLUSIVE", "COMPLETE"]
    summary: str
    limitations: list[str]


class AIModelStatus(BaseModel):
    """Status of optional AI image detection model."""

    available: bool = False
    status: Literal["available", "unavailable", "failed"] = "unavailable"
    model_name: str | None = None
    message: str = (
        "AI detection model unavailable — traditional forensic analysis is still active."
    )
    warning: str | None = None


class AnalyzeResponse(BaseModel):
    """Structured analyze response."""

    success: bool = True
    application: str = "TruthLens"
    phase: Literal[
        "phase_1",
        "phase_2a",
        "phase_2b",
        "phase_2c",
        "phase_2d",
        "phase_2e",
        "phase_3",
    ] = "phase_3"
    image_properties: ImageProperties
    perceptual_hash: str | None = None
    sha256: str = Field(min_length=64, max_length=64)
    analyses: list[AnalysisItem] = Field(default_factory=list)
    assessment: Assessment
    ai_model: AIModelStatus = Field(default_factory=AIModelStatus)
    model_status: str = Field(
        default="AI detection model unavailable — traditional forensic analysis is still active."
    )


class VideoProperties(BaseModel):
    """Extracted container, codec, stream, and dimension characteristics."""

    filename: str | None = None
    container_format: str
    format_long_name: str | None = None
    video_codec: str
    video_codec_long_name: str | None = None
    resolution: str
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    aspect_ratio: str
    duration_seconds: float = Field(ge=0.0)
    duration_formatted: str
    fps: float = Field(ge=0.0)
    frame_count: int = Field(ge=0)
    bit_rate_bps: int | None = None
    size_bytes: int = Field(ge=0)
    size_readable: str
    has_audio: bool = False
    audio_codec: str | None = None
    audio_sample_rate: int | None = None
    audio_channels: int | None = None
    tags: dict[str, str] = Field(default_factory=dict)


class VideoIntegrity(BaseModel):
    """Cryptographic hash and transmission integrity verification."""

    sha256: str = Field(min_length=64, max_length=64)
    client_sha256: str | None = None
    matches_client_hash: bool | None = None
    integrity_status: Literal["VERIFIED", "MISMATCH", "UNVERIFIED"]
    statement: str


class VideoFrameAnalysis(BaseModel):
    """Deterministic sampled frame and image-level forensic measurements."""

    frame_index: int = Field(ge=0)
    timestamp_seconds: float = Field(ge=0.0)
    timestamp_formatted: str
    thumbnail_data_url: str
    mean_luminance: float = Field(ge=0.0, le=255.0)
    contrast_std: float = Field(ge=0.0)
    dynamic_range: tuple[int, int]
    color_balance: dict[str, float]
    perceptual_hash: str
    is_duplicate_of_index: int | None = None


class TemporalTransition(BaseModel):
    """Frame-to-frame temporal delta and continuity measurement."""

    from_frame_index: int
    to_frame_index: int
    from_timestamp: str
    to_timestamp: str
    time_delta_seconds: float
    mean_absolute_difference: float = Field(ge=0.0, le=100.0)
    mean_squared_error: float = Field(ge=0.0)
    luminance_delta: float = Field(ge=0.0)
    is_scene_transition: bool
    is_frozen_frame: bool
    transition_type: Literal["CONTINUOUS", "SCENE_CUT", "FROZEN", "ELEVATED_CHANGE"]
    description: str


class TemporalAnalysis(BaseModel):
    """Aggregated temporal metrics across all sampled transitions."""

    total_transitions_evaluated: int = Field(ge=0)
    scene_cuts_detected: int = Field(ge=0)
    frozen_intervals_detected: int = Field(ge=0)
    average_frame_delta: float = Field(ge=0.0, le=100.0)
    max_frame_delta: float = Field(ge=0.0, le=100.0)
    max_frame_delta_timestamp: str | None = None
    transitions: list[TemporalTransition] = Field(default_factory=list)
    summary: str


class VideoForensicAssessment(BaseModel):
    """Explainable forensic assessment and limitations."""

    status: Literal["COMPLETE", "INCONCLUSIVE", "REQUIRES_REVIEW"]
    summary: str
    scene_transition_count: int = Field(ge=0)
    frozen_frame_count: int = Field(ge=0)
    duplicate_frame_count: int = Field(ge=0)
    limitations: list[str] = Field(default_factory=list)


class VideoAnalyzeResponse(BaseModel):
    """Complete response contract for video forensic analysis."""

    success: Literal[True] = True
    application: str = "TruthLens"
    module: Literal["video_forensics"] = "video_forensics"
    video_properties: VideoProperties
    integrity: VideoIntegrity
    sampled_frames: list[VideoFrameAnalysis] = Field(default_factory=list)
    temporal_analysis: TemporalAnalysis
    assessment: VideoForensicAssessment
    disclosures: list[str] = Field(default_factory=list)


class AudioProperties(BaseModel):
    """Validated audio identity and container/stream properties."""

    filename: str | None = None
    format: str
    codec: str
    sample_rate: int = Field(gt=0)
    channels: int = Field(gt=0)
    channel_layout: str
    bit_depth: int | None = None
    bit_rate_bps: int | None = None
    duration_seconds: float = Field(ge=0.0)
    duration_formatted: str
    size_bytes: int = Field(ge=0)
    size_readable: str
    tags: dict[str, str] = Field(default_factory=dict)


class AudioIntegrity(BaseModel):
    """Cryptographic hash and transmission integrity verification."""

    sha256: str = Field(min_length=64, max_length=64)
    client_sha256: str | None = None
    matches_client_hash: bool | None = None
    integrity_status: Literal["VERIFIED", "MISMATCH", "UNVERIFIED"]
    statement: str


class WaveformAnalysis(BaseModel):
    """Deterministic waveform metrics and amplitude envelope."""

    peak_amplitude: float = Field(ge=0.0)
    peak_dbfs: float
    rms_amplitude: float = Field(ge=0.0)
    rms_dbfs: float
    crest_factor_db: float = Field(ge=0.0)
    dynamic_range_db: float = Field(ge=0.0)
    clipping_sample_count: int = Field(ge=0)
    clipping_percentage: float = Field(ge=0.0, le=100.0)
    is_clipping_detected: bool
    silence_sample_count: int = Field(ge=0)
    silence_percentage: float = Field(ge=0.0, le=100.0)
    zero_crossing_rate: float = Field(ge=0.0)
    downsampled_envelope: list[float] = Field(default_factory=list)


class FrequencyBandEnergy(BaseModel):
    """Acoustic energy distribution across a designated frequency band."""

    band_name: str
    frequency_range_hz: tuple[float, float]
    energy_percentage: float = Field(ge=0.0, le=100.0)
    energy_dbfs: float


class FrequencyAnalysis(BaseModel):
    """Spectral characteristics computed via Fast Fourier Transform (FFT)."""

    spectral_centroid_hz: float = Field(ge=0.0)
    spectral_rolloff_hz: float = Field(ge=0.0)
    spectral_bandwidth_hz: float = Field(ge=0.0)
    spectral_flatness: float = Field(ge=0.0, le=1.0)
    dominant_frequency_hz: float = Field(ge=0.0)
    frequency_bands: list[FrequencyBandEnergy] = Field(default_factory=list)
    spectrum_envelope: list[float] = Field(default_factory=list)


class AudioSegmentMetric(BaseModel):
    """Temporal window measurement for amplitude and continuity monitoring."""

    segment_index: int = Field(ge=0)
    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(ge=0.0)
    start_formatted: str
    end_formatted: str
    rms_dbfs: float
    peak_dbfs: float
    is_silence: bool
    is_amplitude_spike: bool


class AudioTemporalAnalysis(BaseModel):
    """Temporal continuity and segment-level amplitude tracking."""

    total_segments_evaluated: int = Field(ge=0)
    active_segments_count: int = Field(ge=0)
    silent_segments_count: int = Field(ge=0)
    amplitude_spikes_detected: int = Field(ge=0)
    max_step_delta_db: float = Field(ge=0.0)
    max_step_delta_timestamp: str | None = None
    segments: list[AudioSegmentMetric] = Field(default_factory=list)
    summary: str


class SignalQualityIndicators(BaseModel):
    """Acoustic quality, noise floor, channel balance, and lossy compression markers."""

    noise_floor_dbfs: float
    channel_imbalance_db: float | None = None
    channel_correlation: float | None = None
    estimated_high_frequency_cutoff_hz: float | None = None
    lossy_compression_heuristic: str | None = None
    distortion_risk: Literal["LOW", "MODERATE", "ELEVATED"]
    summary: str


class AudioForensicAssessment(BaseModel):
    """Explainable forensic assessment, detected anomalies, and limitations."""

    status: Literal["COMPLETE", "INCONCLUSIVE", "REQUIRES_REVIEW"]
    summary: str
    clipping_detected: bool
    spikes_detected: int = Field(ge=0)
    anomalies_detected: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class AudioAnalyzeResponse(BaseModel):
    """Complete response contract for audio forensic analysis."""

    success: Literal[True] = True
    application: str = "TruthLens"
    module: Literal["audio_forensics"] = "audio_forensics"
    analysis_id: str
    audio_properties: AudioProperties
    integrity: AudioIntegrity
    waveform_analysis: WaveformAnalysis
    frequency_analysis: FrequencyAnalysis
    temporal_analysis: AudioTemporalAnalysis
    quality_indicators: SignalQualityIndicators
    assessment: AudioForensicAssessment
    disclosures: list[str] = Field(default_factory=list)
    processing_duration_ms: float = Field(ge=0.0)


class ErrorDetail(BaseModel):
    """Client-safe error detail."""

    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    """Standard error envelope."""

    success: Literal[False] = False
    error: ErrorDetail


# ---------------------------------------------------------------------------
# Phase 5: Text & Context Notes Forensics Models
# ---------------------------------------------------------------------------


class TextUserSuppliedMetadata(BaseModel):
    """Unverified metadata/context claimed by the submitting investigator or source."""

    source_label: str | None = None
    claimed_timestamp: str | None = None
    claimed_context: str | None = None
    original_filename: str | None = None
    authenticated: Literal[False] = False
    trust_status: Literal["UNVERIFIED_USER_CLAIM"] = "UNVERIFIED_USER_CLAIM"
    statement: str


class TextServerProcessingMetadata(BaseModel):
    """Server-observed processing metadata recorded at analysis time."""

    processed_at_utc: str
    server_engine: str = "TruthLens Text & Context Notes Forensics"
    processing_duration_ms: float = Field(ge=0.0)
    statement: str


class TextProvenance(BaseModel):
    """Distinct provenance layers separating original bytes, normalized text, and claims."""

    input_mode: Literal["pasted_text", "file_upload"]
    encoding_detected: Literal["utf-8", "utf-8-bom"]
    bom_present: bool
    original_byte_length: int = Field(ge=0)
    original_bytes_sha256: str
    normalized_representation_form: Literal["NFC"] = "NFC"
    normalized_byte_length: int = Field(ge=0)
    normalized_representation_sha256: str
    client_sha256: str | None = None
    matches_client_hash: bool | None = None
    hash_integrity_status: Literal["VERIFIED", "MISMATCH", "UNVERIFIED"]
    integrity_statement: str
    user_supplied_metadata: TextUserSuppliedMetadata
    server_processing_metadata: TextServerProcessingMetadata


class TextStatistics(BaseModel):
    """Deterministic text count and lexical metrics."""

    character_count: int = Field(ge=0)
    character_count_no_whitespace: int = Field(ge=0)
    normalized_character_count: int = Field(ge=0)
    word_count: int = Field(ge=0)
    unique_word_count: int = Field(ge=0)
    sentence_count: int = Field(ge=0)
    paragraph_count: int = Field(ge=0)
    line_count: int = Field(ge=0)
    average_word_length: float = Field(ge=0.0)
    average_words_per_sentence: float = Field(ge=0.0)
    lexical_diversity_ttr: float = Field(ge=0.0, le=1.0)


class UnicodeFindingItem(BaseModel):
    """A single invisible, BiDi, or script-mixing Unicode observation."""

    category: Literal[
        "zero_width",
        "bidi_control",
        "format_char",
        "invisible_separator",
        "mixed_script_token",
        "non_nfc_sequence",
        "nfkc_compatibility_variant",
    ]
    codepoint: str
    unicode_name: str
    offset: int = Field(ge=0)
    excerpt: str
    explanation: str


class ScriptDistributionItem(BaseModel):
    """Deterministic Unicode script distribution (not language identification)."""

    script: str
    character_count: int = Field(ge=0)
    percentage: float = Field(ge=0.0, le=100.0)


class UnicodeAnalysis(BaseModel):
    """Unicode normalization deltas, invisible/suspicious chars, and script observations."""

    is_nfc_normalized: bool
    is_nfkc_normalized: bool
    nfc_delta_chars: int = Field(ge=0)
    nfkc_delta_chars: int = Field(ge=0)
    invisible_char_count: int = Field(ge=0)
    bidi_control_count: int = Field(ge=0)
    mixed_script_token_count: int = Field(ge=0)
    total_suspicious_findings: int = Field(ge=0)
    findings: list[UnicodeFindingItem] = Field(default_factory=list)
    findings_truncated: bool = False
    script_distribution: list[ScriptDistributionItem] = Field(default_factory=list)
    method: str
    limitations: list[str] = Field(default_factory=list)


class ControlAndWhitespaceAnalysis(BaseModel):
    """Control characters, line endings, and whitespace irregularity observations."""

    control_char_count: int = Field(ge=0)
    control_char_samples: list[dict[str, Any]] = Field(default_factory=list)
    line_ending_style: Literal[
        "LF", "CRLF", "CR", "MIXED", "UNICODE_SEPARATOR", "NONE"
    ]
    lf_count: int = Field(ge=0)
    crlf_count: int = Field(ge=0)
    cr_count: int = Field(ge=0)
    unicode_line_separator_count: int = Field(ge=0)
    trailing_whitespace_lines: int = Field(ge=0)
    consecutive_multi_space_runs: int = Field(ge=0)
    non_standard_space_count: int = Field(ge=0)
    mixed_indentation_lines: int = Field(ge=0)
    anomalies: list[str] = Field(default_factory=list)
    method: str
    limitations: list[str] = Field(default_factory=list)


class RepeatedPhraseItem(BaseModel):
    """Repeated n-gram phrase observed in the text."""

    phrase: str
    ngram_size: int = Field(ge=2)
    occurrences: int = Field(ge=2)


class StructuralConsistencyAnalysis(BaseModel):
    """Repeated phrases, duplicate lines, and formatting irregularity observations."""

    repeated_phrases: list[RepeatedPhraseItem] = Field(default_factory=list)
    duplicate_line_count: int = Field(ge=0)
    duplicate_lines_sample: list[str] = Field(default_factory=list)
    formatting_irregularities: list[str] = Field(default_factory=list)
    markup_or_code_patterns_detected: list[str] = Field(default_factory=list)
    quote_style: Literal["STRAIGHT_ONLY", "TYPOGRAPHIC_ONLY", "MIXED", "NONE"]
    dash_style: Literal["ASCII_HYPHEN_ONLY", "UNICODE_DASH_ONLY", "MIXED", "NONE"]
    line_length_mean: float = Field(ge=0.0)
    line_length_std: float = Field(ge=0.0)
    method: str
    limitations: list[str] = Field(default_factory=list)


class ExtractedTimestampPattern(BaseModel):
    """Passively extracted date, time, or timezone claim from text."""

    raw_text: str
    pattern_type: Literal[
        "iso8601", "written_date", "numeric_date", "time_of_day", "timezone_token"
    ]
    offset: int = Field(ge=0)
    timezone_indicator: str | None = None
    timezone_status: Literal[
        "EXPLICIT_UTC_OR_OFFSET", "NAMED_ABBREVIATION_AMBIGUOUS", "NO_TIMEZONE"
    ]
    provenance_status: Literal["UNVERIFIED_TEXT_CLAIM"] = "UNVERIFIED_TEXT_CLAIM"


class TimestampExtractionAnalysis(BaseModel):
    """Extracted date, timestamp, and timezone patterns without provenance claims."""

    total_matches: int = Field(ge=0)
    matches: list[ExtractedTimestampPattern] = Field(default_factory=list)
    matches_truncated: bool = False
    method: str
    limitations: list[str] = Field(default_factory=list)


class ExtractedUrlPattern(BaseModel):
    """Passively parsed URL or domain string (no network requests performed)."""

    raw_text: str
    kind: Literal["url", "domain"]
    scheme: str | None = None
    domain: str
    path: str | None = None
    is_punycode: bool = False
    has_non_ascii_domain: bool = False
    offset: int = Field(ge=0)


class UrlDomainExtractionAnalysis(BaseModel):
    """Passive URL and domain extraction results without external lookups."""

    total_matches: int = Field(ge=0)
    unique_domains: list[str] = Field(default_factory=list)
    matches: list[ExtractedUrlPattern] = Field(default_factory=list)
    matches_truncated: bool = False
    network_requests_performed: Literal[False] = False
    method: str
    limitations: list[str] = Field(default_factory=list)


class LanguageIdentificationStatus(BaseModel):
    """Honest language identification status based on installed dependencies."""

    status: Literal["UNAVAILABLE", "AVAILABLE"]
    detected_language: str | None = None
    confidence: float | None = None
    method: str
    reason: str
    limitations: list[str] = Field(default_factory=list)


class TextMethodologyEntry(BaseModel):
    """Per-domain detection method and limitations."""

    domain: str
    method: str
    limitations: list[str] = Field(default_factory=list)


class TextForensicAssessment(BaseModel):
    """Synthesized, explainable assessment for Text & Context Notes."""

    status: Literal["COMPLETE", "REQUIRES_REVIEW"]
    summary: str
    key_observations: list[str] = Field(default_factory=list)
    review_triggers: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class TextAnalyzeResponse(BaseModel):
    """Complete response contract for Phase 5 text & context notes forensics."""

    success: Literal[True] = True
    application: str = "TruthLens"
    module: Literal["text_forensics"] = "text_forensics"
    analysis_id: str
    provenance: TextProvenance
    statistics: TextStatistics
    unicode_analysis: UnicodeAnalysis
    whitespace_and_controls: ControlAndWhitespaceAnalysis
    structural_analysis: StructuralConsistencyAnalysis
    timestamp_extraction: TimestampExtractionAnalysis
    url_domain_extraction: UrlDomainExtractionAnalysis
    language_identification: LanguageIdentificationStatus
    methodology: list[TextMethodologyEntry] = Field(default_factory=list)
    assessment: TextForensicAssessment
    disclosures: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Phase 4: Cross-Modal Forensics Models
# ---------------------------------------------------------------------------


class EvidencePayloadItem(BaseModel):
    """An analyzed evidence item submitted for cross-modal correlation."""

    evidence_id: str = Field(min_length=1, max_length=100)
    media_type: Literal["image", "video", "audio", "text"]
    file_name: str = Field(min_length=1, max_length=255)
    sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")
    analysis_id: str | None = Field(default=None, max_length=100)
    image_analysis: AnalyzeResponse | None = None
    video_analysis: VideoAnalyzeResponse | None = None
    audio_analysis: AudioAnalyzeResponse | None = None
    text_analysis: TextAnalyzeResponse | None = None

    @model_validator(mode="after")
    def validate_matching_payload(self) -> "EvidencePayloadItem":
        if self.media_type == "image":
            if not self.image_analysis:
                raise ValueError(f"Evidence '{self.evidence_id}' has media_type 'image' but image_analysis is missing.")
            if self.video_analysis or self.audio_analysis or self.text_analysis:
                raise ValueError(f"Evidence '{self.evidence_id}' has media_type 'image' but received non-image analysis payload.")
        elif self.media_type == "video":
            if not self.video_analysis:
                raise ValueError(f"Evidence '{self.evidence_id}' has media_type 'video' but video_analysis is missing.")
            if self.image_analysis or self.audio_analysis or self.text_analysis:
                raise ValueError(f"Evidence '{self.evidence_id}' has media_type 'video' but received non-video analysis payload.")
        elif self.media_type == "audio":
            if not self.audio_analysis:
                raise ValueError(f"Evidence '{self.evidence_id}' has media_type 'audio' but audio_analysis is missing.")
            if self.image_analysis or self.video_analysis or self.text_analysis:
                raise ValueError(f"Evidence '{self.evidence_id}' has media_type 'audio' but received non-audio analysis payload.")
        elif self.media_type == "text":
            if not self.text_analysis:
                raise ValueError(f"Evidence '{self.evidence_id}' has media_type 'text' but text_analysis is missing.")
            if self.image_analysis or self.video_analysis or self.audio_analysis:
                raise ValueError(f"Evidence '{self.evidence_id}' has media_type 'text' but received non-text analysis payload.")
        return self


class CrossModalCorrelateRequest(BaseModel):
    """Request envelope for cross-modal correlation analysis."""

    investigation_id: str | None = Field(default=None, max_length=100)
    evidence_items: list[EvidencePayloadItem] = Field(min_length=2, max_length=10)
    time_sync_tolerance_ms: float = Field(default=150.0, ge=50.0, le=1000.0)

    @model_validator(mode="after")
    def validate_unique_evidence_ids(self) -> "CrossModalCorrelateRequest":
        ids = [item.evidence_id for item in self.evidence_items]
        if len(ids) != len(set(ids)):
            raise ValueError("All evidence_items submitted for cross-modal correlation must have unique evidence_id values.")
        return self


class ImageVideoCorrelation(BaseModel):
    """Correlation result between an image and video sampled frames."""

    image_evidence_id: str
    video_evidence_id: str
    image_filename: str
    video_filename: str
    image_perceptual_hash: str | None = None
    closest_frame_index: int | None = None
    closest_frame_timestamp: str | None = None
    closest_frame_timestamp_seconds: float | None = None
    candidate_frame_indices: list[int] = Field(default_factory=list)
    hamming_distance: int = Field(ge=0, le=64)
    visual_similarity_score: float = Field(ge=0.0, le=1.0)
    match_classification: Literal[
        "EXACT_HASH_MATCH",
        "SIMILARITY_CANDIDATE",
        "DISSIMILAR",
        "INCONCLUSIVE",
    ]
    dimension_comparison: dict[str, Any] = Field(default_factory=dict)
    timestamp_comparison: dict[str, Any] = Field(default_factory=dict)
    metadata_comparison: dict[str, Any] = Field(default_factory=dict)
    observations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class EventAlignmentPair(BaseModel):
    """A matched video scene-cut and audio amplitude-spike transition."""

    video_cut_timestamp_seconds: float
    audio_spike_timestamp_seconds: float
    time_delta_ms: float
    video_timestamp_formatted: str
    audio_timestamp_formatted: str


class VideoAudioCorrelation(BaseModel):
    """Correlation result between a video and audio track."""

    video_evidence_id: str
    audio_evidence_id: str
    video_filename: str
    audio_filename: str
    is_embedded_track: bool
    has_shared_time_origin: bool
    tolerance_ms: float
    total_video_scene_cuts: int = Field(ge=0)
    total_audio_spikes: int = Field(ge=0)
    matched_events_count: int = Field(ge=0)
    unmatched_video_cuts_count: int = Field(ge=0)
    unmatched_audio_spikes_count: int = Field(ge=0)
    synchronization_ratio: float = Field(ge=0.0, le=1.0)
    matched_pairs: list[EventAlignmentPair] = Field(default_factory=list)
    unmatched_video_cuts: list[float] = Field(default_factory=list)
    unmatched_audio_spikes: list[float] = Field(default_factory=list)
    duration_comparison: dict[str, Any] = Field(default_factory=dict)
    correlation_status: Literal[
        "SYNCHRONIZED_CUTS_OBSERVED",
        "ASYNCHRONOUS_AUDIO_TRACK",
        "NO_SIGNIFICANT_TRANSITIONS",
        "INCONCLUSIVE",
    ]
    observations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ImageAudioCorrelation(BaseModel):
    """Correlation result between an image and audio recording."""

    image_evidence_id: str
    audio_evidence_id: str
    image_filename: str
    audio_filename: str
    correlation_scope: Literal["METADATA_AND_CHRONOLOGY_ONLY"] = "METADATA_AND_CHRONOLOGY_ONLY"
    temporal_containment: Literal["WITHIN_AUDIO_WINDOW", "OUTSIDE_AUDIO_WINDOW", "INCONCLUSIVE"]
    time_delta_seconds: float | None = None
    device_congruence: Literal["CONGRUENT", "DIVERGENT", "UNKNOWN"]
    observations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ChronologicalEvent(BaseModel):
    """A single timeline entry in the unified incident chronology."""

    evidence_id: str
    media_type: Literal["image", "video", "audio", "text"]
    filename: str
    event_type: Literal["point_in_time", "recording_interval", "text_note"]
    timestamp_raw: str | None = None
    timestamp_utc: str | None = None
    timestamp_source: str
    timezone_status: Literal["UTC_VERIFIED", "TIMEZONE_PRESERVED", "UNKNOWN_TIMEZONE", "MISSING"]
    duration_seconds: float | None = None
    description: str


class UnifiedAssessment(BaseModel):
    """Synthesized cross-modal forensic assessment across all evaluated evidence."""

    status: Literal["COMPLETE", "INCONCLUSIVE", "REQUIRES_REVIEW"]
    evidence_count: int = Field(ge=2)
    modalities_present: list[str] = Field(default_factory=list)
    supporting_observations: list[str] = Field(default_factory=list)
    conflicting_observations: list[str] = Field(default_factory=list)
    inconclusive_observations: list[str] = Field(default_factory=list)
    executive_summary: str
    overall_limitations: list[str] = Field(default_factory=list)


class CrossModalCorrelateResponse(BaseModel):
    """Complete response payload for cross-modal forensic correlation."""

    success: Literal[True] = True
    application: str = "TruthLens"
    module: Literal["cross_modal_forensics"] = "cross_modal_forensics"
    correlation_id: str
    investigation_id: str | None = None
    evidence_count: int = Field(ge=2)
    image_video_correlations: list[ImageVideoCorrelation] = Field(default_factory=list)
    video_audio_correlations: list[VideoAudioCorrelation] = Field(default_factory=list)
    image_audio_correlations: list[ImageAudioCorrelation] = Field(default_factory=list)
    chronological_timeline: list[ChronologicalEvent] = Field(default_factory=list)
    assessment: UnifiedAssessment
    disclosures: list[str] = Field(default_factory=list)
    processing_duration_ms: float = Field(ge=0.0)


# ---------------------------------------------------------------------------
# Phase 6: Evidence Comparison Models
# ---------------------------------------------------------------------------


class EvidenceCompareRequest(BaseModel):
    """Request payload for comparing two previously analyzed evidence items."""

    investigation_id: str | None = Field(default=None, max_length=100)
    evidence_a: EvidencePayloadItem
    evidence_b: EvidencePayloadItem
    text_content_a: str | None = Field(default=None, max_length=100_000)
    text_content_b: str | None = Field(default=None, max_length=100_000)
    time_sync_tolerance_ms: float = Field(default=150.0, ge=50.0, le=1000.0)

    @model_validator(mode="after")
    def validate_distinct_evidence(self) -> "EvidenceCompareRequest":
        if self.evidence_a.evidence_id == self.evidence_b.evidence_id:
            raise ValueError(
                "evidence_a and evidence_b must have distinct evidence_id values."
            )
        return self


class ComparisonIntegritySummary(BaseModel):
    """Cryptographic digest comparison and trust caveats."""

    sha256_a: str
    sha256_b: str
    sha256_equal: bool
    integrity_note: str


class ComparisonMetadataDiff(BaseModel):
    """Structured attribute-level comparison row."""

    attribute: str
    value_a: str
    value_b: str
    relation: Literal["MATCH", "DIFFERENT", "UNAVAILABLE"]


class EvidenceCompareResponse(BaseModel):
    """Complete structured response for Phase 6 Evidence Comparison."""

    success: Literal[True] = True
    application: str = "TruthLens"
    module: Literal["evidence_comparison"] = "evidence_comparison"
    comparison_id: str
    investigation_id: str | None = None
    comparison_kind: Literal[
        "IMAGE_IMAGE",
        "VIDEO_VIDEO",
        "AUDIO_AUDIO",
        "TEXT_TEXT",
        "CROSS_MODAL",
    ]
    status: Literal[
        "MATCH_OBSERVED",
        "SIMILARITY_OBSERVED",
        "DIFFERENCES_OBSERVED",
        "INCONCLUSIVE",
    ]
    summary: str
    evidence_a_id: str
    evidence_b_id: str
    evidence_a_filename: str
    evidence_b_filename: str
    media_type_a: Literal["image", "video", "audio", "text"]
    media_type_b: Literal["image", "video", "audio", "text"]
    integrity: ComparisonIntegritySummary
    attribute_rows: list[ComparisonMetadataDiff] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    observations: list[str] = Field(default_factory=list)
    what_it_establishes: list[str] = Field(default_factory=list)
    what_it_cannot_establish: list[str] = Field(default_factory=list)
    methodology: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    cross_modal_result: CrossModalCorrelateResponse | None = None
    processing_duration_ms: float = Field(ge=0.0)
