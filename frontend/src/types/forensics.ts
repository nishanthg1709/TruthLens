export type EvidenceMediaType = 'image' | 'video' | 'audio' | 'text';

export type InvestigationCategory =
  | 'Media Verification'
  | 'Disinformation Review'
  | 'Deepfake Investigation'
  | 'Document & Provenance'
  | 'Incident Response'
  | 'Academic Research';

export type InvestigationStatus = 'Active' | 'In Review' | 'Completed' | 'Archived';

export type EvidenceAnalysisStatus =
  | 'Unanalyzed'
  | 'Queued'
  | 'Analyzing'
  | 'Analyzed'
  | 'Requires Review'
  | 'Engine Unavailable'
  | 'Failed';

export type HashOrigin = 'local_sha256' | 'server_sha256' | 'unavailable';

export interface CustodyEvent {
  id: string;
  timestamp: string;
  action: string;
  actor: string;
  origin: 'local_client' | 'forensic_backend' | 'investigator' | 'demo_fixture';
  details: string;
}

export interface InvestigatorNote {
  id: string;
  author: string;
  createdAt: string;
  content: string;
  category: 'Observation' | 'Context' | 'Limitation' | 'Manual Check';
}

export interface RegionObservation {
  regionId: string; // r0_c0 .. r3_c3
  row: number;
  col: number;
  flagged: boolean;
  reviewLevel: 'Nominal' | 'Elevated' | 'Requires Review' | 'Unavailable';
  deviationIndex?: number;
  neighborContrast?: number;
  signals: string[];
  observations: string[];
  limitations: string[];
}

export interface DomainObservationBlock {
  domainKey: 'metadata' | 'compression' | 'noise' | 'frequency' | 'spatial';
  title: string;
  isIndependentDomain: boolean;
  status: 'Available' | 'Limited' | 'Inconclusive' | 'Not Available' | 'Failed';
  indicatorCount: number;
  summary: string;
  observations: string[];
  technicalValues: Record<string, string | number | boolean | null>;
  limitations: string[];
}

export interface SynthesisObservation {
  status: DomainObservationBlock['status'];
  relationship: string | null;
  summary: string | null;
  keyObservations: string[];
  limitations: string[];
}

export interface FrequencySpectrumPoint {
  band: string;
  magnitude: number;
  referenceBaseline?: number;
}

export interface AIModelStatus {
  available: boolean;
  status: 'available' | 'unavailable' | 'failed' | 'unknown';
  modelName?: string | null;
  message: string;
  warning?: string | null;
}

export interface ImageForensicResult {
  analysisId: string;
  analyzedAt: string;
  isDemoData: boolean;
  engineVersion: string;
  source: 'backend_api' | 'demo_fixture';
  completionStatus: 'Completed' | 'Partial';
  assessmentStatus?: 'INCOMPLETE' | 'INCONCLUSIVE' | 'COMPLETE';
  independentDomainsAvailable: number;
  regionsRequiringReview: number;
  regionsAnalyzed?: number;
  evidenceStrengthDescriptor: string;
  summaryObservations: string[];
  limitations: string[];
  recommendedManualChecks: string[];
  alternativeExplanations: string[];
  sanitizedMetadata: Record<string, string | number>;
  gpsStrippedNotice: boolean;
  domains: DomainObservationBlock[];
  synthesis?: SynthesisObservation;
  regions: RegionObservation[];
  frequencyProfile: FrequencySpectrumPoint[];
  modelStatus?: AIModelStatus;
  visualizations: {
    elaDataUrl?: string | null;
    noiseDataUrl?: string | null;
    frequencyDataUrl?: string | null;
    regionalHeatmapDataUrl?: string | null;
  };
  rawResponse?: unknown;
}

export interface EvidenceItem {
  id: string;
  investigationId: string | null;
  fileName: string;
  mediaType: EvidenceMediaType;
  mimeType: string;
  fileSizeBytes: number;
  uploadedAt: string;
  sha256: string | null;
  hashOrigin: HashOrigin;
  dimensions?: { width: number; height: number; megapixels: number };
  durationSeconds?: number;
  sampleRate?: number;
  channels?: number;
  previewUrl?: string;
  textContent?: string;
  analysisStatus: EvidenceAnalysisStatus;
  analysisResult?: ImageForensicResult | null;
  imageAnalysis?: ImageForensicResult | null;
  videoAnalysis?: VideoForensicResult | null;
  audioAnalysis?: AudioForensicResult | null;
  textAnalysis?: TextForensicResult | null;
  notes: InvestigatorNote[];
  custodyLog: CustodyEvent[];
  isDemoData?: boolean;
  sourceContext?: string;
}

export interface Investigation {
  id: string;
  caseReference: string;
  title: string;
  description: string;
  category: InvestigationCategory;
  investigator: string;
  status: InvestigationStatus;
  selectedModules: string[];
  contextualNotes: string;
  createdAt: string;
  updatedAt: string;
  evidenceIds: string[];
  reportGeneratedAt?: string | null;
  isDemoData?: boolean;
}

export interface ActivityFeedItem {
  id: string;
  timestamp: string;
  type:
    | 'evidence_uploaded'
    | 'analysis_started'
    | 'analysis_completed'
    | 'report_generated'
    | 'human_review_added'
    | 'investigation_created';
  title: string;
  detail: string;
  investigationId?: string;
  evidenceId?: string;
  isDemoData: boolean;
}

export interface BackendHealthState {
  status: 'checking' | 'connected' | 'disconnected';
  analysisEndpointStatus:
    | 'checking'
    | 'available'
    | 'partial'
    | 'unavailable'
    | 'unreachable'
    | 'unknown';
  apiBaseUrl: string;
  lastCheckedAt: string | null;
  lastSuccessAt: string | null;
  responseTimeMs: number | null;
  version: string | null;
  supportedFormats: string[];
  limits: {
    maxFileSizeMb: number;
    maxDimensionPx: number;
    maxMegapixels: number;
  };
  errorMessage: string | null;
  analysisEndpointError: string | null;
  endpointsConfirmed: {
    health: boolean;
    analyze: boolean;
  };
}

export interface AppSettings {
  theme: 'dark' | 'light';
  animationsEnabled: boolean;
  compactMode: boolean;
  reducedMotion: boolean;
  highContrast: boolean;
  textScale: 'standard' | 'large' | 'compact';
  apiBaseUrl: string;
  showGridOverlayByDefault: boolean;
  showRegionIdsOnGrid: boolean;
  highlightFlaggedRegions: boolean;
}

export interface ReportConfig {
  title: string;
  investigationId: string;
  reportDate: string;
  preparedBy: string;
  selectedEvidenceIds: string[];
  investigatorNotes: string;
  conclusionDraft: string;
  sections: {
    cover: boolean;
    investigationDetails: boolean;
    executiveSummary: boolean;
    evidenceInventory: boolean;
    fileIntegrity: boolean;
    analysisMethods: boolean;
    observedIndicators: boolean;
    regionObservations: boolean;
    supportingEvidence: boolean;
    crossModalObservations: boolean;
    limitations: boolean;
    alternativeExplanations: boolean;
    recommendedVerification: boolean;
    investigatorNotes: boolean;
    conclusion: boolean;
  };
}

export interface ToastMessage {
  id: string;
  title: string;
  description?: string;
  tone: 'info' | 'success' | 'caution' | 'alert';
}

export interface VideoProperties {
  filename?: string | null;
  container_format: string;
  format_long_name?: string | null;
  video_codec: string;
  video_codec_long_name?: string | null;
  resolution: string;
  width: number;
  height: number;
  aspect_ratio: string;
  duration_seconds: number;
  duration_formatted: string;
  fps: number;
  frame_count: number;
  bit_rate_bps?: number | null;
  size_bytes: number;
  size_readable: string;
  has_audio: boolean;
  audio_codec?: string | null;
  audio_sample_rate?: number | null;
  audio_channels?: number | null;
  tags: Record<string, string>;
}

export interface VideoIntegrity {
  sha256: string;
  client_sha256?: string | null;
  matches_client_hash?: boolean | null;
  integrity_status: 'VERIFIED' | 'MISMATCH' | 'UNVERIFIED';
  statement: string;
}

export interface VideoFrameAnalysis {
  frame_index: number;
  timestamp_seconds: number;
  timestamp_formatted: string;
  thumbnail_data_url: string;
  mean_luminance: number;
  contrast_std: number;
  dynamic_range: [number, number];
  color_balance: { r: number; g: number; b: number };
  perceptual_hash: string;
  is_duplicate_of_index?: number | null;
}

export interface TemporalTransition {
  from_frame_index: number;
  to_frame_index: number;
  from_timestamp: string;
  to_timestamp: string;
  time_delta_seconds: number;
  mean_absolute_difference: number;
  mean_squared_error: number;
  luminance_delta: number;
  is_scene_transition: boolean;
  is_frozen_frame: boolean;
  transition_type: 'CONTINUOUS' | 'SCENE_CUT' | 'FROZEN' | 'ELEVATED_CHANGE';
  description: string;
}

export interface TemporalAnalysis {
  total_transitions_evaluated: number;
  scene_cuts_detected: number;
  frozen_intervals_detected: number;
  average_frame_delta: number;
  max_frame_delta: number;
  max_frame_delta_timestamp?: string | null;
  transitions: TemporalTransition[];
  summary: string;
}

export interface VideoForensicAssessment {
  status: 'COMPLETE' | 'INCONCLUSIVE' | 'REQUIRES_REVIEW';
  summary: string;
  scene_transition_count: number;
  frozen_frame_count: number;
  duplicate_frame_count: number;
  limitations: string[];
}

export interface VideoForensicResult {
  success: true;
  application: string;
  module: 'video_forensics';
  video_properties: VideoProperties;
  integrity: VideoIntegrity;
  sampled_frames: VideoFrameAnalysis[];
  temporal_analysis: TemporalAnalysis;
  assessment: VideoForensicAssessment;
  disclosures: string[];
}

export interface AudioProperties {
  filename?: string | null;
  format: string;
  codec: string;
  sample_rate: number;
  channels: number;
  channel_layout: string;
  bit_depth?: number | null;
  bit_rate_bps?: number | null;
  duration_seconds: number;
  duration_formatted: string;
  size_bytes: number;
  size_readable: string;
  tags: Record<string, string>;
}

export interface AudioIntegrity {
  sha256: string;
  client_sha256?: string | null;
  matches_client_hash?: boolean | null;
  integrity_status: 'VERIFIED' | 'MISMATCH' | 'UNVERIFIED';
  statement: string;
}

export interface WaveformAnalysis {
  peak_amplitude: number;
  peak_dbfs: number;
  rms_amplitude: number;
  rms_dbfs: number;
  crest_factor_db: number;
  dynamic_range_db: number;
  clipping_sample_count: number;
  clipping_percentage: number;
  is_clipping_detected: boolean;
  silence_sample_count: number;
  silence_percentage: number;
  zero_crossing_rate: number;
  downsampled_envelope: number[];
}

export interface FrequencyBandEnergy {
  band_name: string;
  frequency_range_hz: [number, number];
  energy_percentage: number;
  energy_dbfs: number;
}

export interface FrequencyAnalysis {
  spectral_centroid_hz: number;
  spectral_rolloff_hz: number;
  spectral_bandwidth_hz: number;
  spectral_flatness: number;
  dominant_frequency_hz: number;
  frequency_bands: FrequencyBandEnergy[];
  spectrum_envelope: number[];
}

export interface AudioSegmentMetric {
  segment_index: number;
  start_seconds: number;
  end_seconds: number;
  start_formatted: string;
  end_formatted: string;
  rms_dbfs: number;
  peak_dbfs: number;
  is_silence: boolean;
  is_amplitude_spike: boolean;
}

export interface AudioTemporalAnalysis {
  total_segments_evaluated: number;
  active_segments_count: number;
  silent_segments_count: number;
  amplitude_spikes_detected: number;
  max_step_delta_db: number;
  max_step_delta_timestamp?: string | null;
  segments: AudioSegmentMetric[];
  summary: string;
}

export interface SignalQualityIndicators {
  noise_floor_dbfs: number;
  channel_imbalance_db?: number | null;
  channel_correlation?: number | null;
  estimated_high_frequency_cutoff_hz?: number | null;
  lossy_compression_heuristic?: string | null;
  distortion_risk: 'LOW' | 'MODERATE' | 'ELEVATED';
  summary: string;
}

export interface AudioForensicAssessment {
  status: 'COMPLETE' | 'INCONCLUSIVE' | 'REQUIRES_REVIEW';
  summary: string;
  clipping_detected: boolean;
  spikes_detected: number;
  anomalies_detected: string[];
  limitations: string[];
}

export interface AudioForensicResult {
  success: true;
  application: string;
  module: 'audio_forensics';
  analysis_id: string;
  audio_properties: AudioProperties;
  integrity: AudioIntegrity;
  waveform_analysis: WaveformAnalysis;
  frequency_analysis: FrequencyAnalysis;
  temporal_analysis: AudioTemporalAnalysis;
  quality_indicators: SignalQualityIndicators;
  assessment: AudioForensicAssessment;
  disclosures: string[];
  processing_duration_ms: number;
}

export interface EvidenceCompareRequest {
  investigation_id?: string | null;
  evidence_a: EvidencePayloadItem;
  evidence_b: EvidencePayloadItem;
  text_content_a?: string | null;
  text_content_b?: string | null;
  time_sync_tolerance_ms?: number;
}

export interface ComparisonIntegritySummary {
  sha256_a: string;
  sha256_b: string;
  sha256_equal: boolean;
  integrity_note: string;
}

export interface ComparisonMetadataDiff {
  attribute: string;
  value_a: string;
  value_b: string;
  relation: 'MATCH' | 'DIFFERENT' | 'UNAVAILABLE';
}

export interface EvidenceCompareResponse {
  success: true;
  application: string;
  module: 'evidence_comparison';
  comparison_id: string;
  investigation_id?: string | null;
  comparison_kind: 'IMAGE_IMAGE' | 'VIDEO_VIDEO' | 'AUDIO_AUDIO' | 'TEXT_TEXT' | 'CROSS_MODAL';
  status: 'MATCH_OBSERVED' | 'SIMILARITY_OBSERVED' | 'DIFFERENCES_OBSERVED' | 'INCONCLUSIVE';
  summary: string;
  evidence_a_id: string;
  evidence_b_id: string;
  evidence_a_filename: string;
  evidence_b_filename: string;
  media_type_a: EvidenceMediaType;
  media_type_b: EvidenceMediaType;
  integrity: ComparisonIntegritySummary;
  attribute_rows: ComparisonMetadataDiff[];
  metrics: Record<string, unknown>;
  observations: string[];
  what_it_establishes: string[];
  what_it_cannot_establish: string[];
  methodology: string[];
  limitations: string[];
  cross_modal_result?: CrossModalCorrelateResponse | null;
  processing_duration_ms: number;
}

export interface TextUserSuppliedMetadata {
  source_label?: string | null;
  claimed_timestamp?: string | null;
  claimed_context?: string | null;
  original_filename?: string | null;
  authenticated: false;
  trust_status: 'UNVERIFIED_USER_CLAIM';
  statement: string;
}

export interface TextServerProcessingMetadata {
  processed_at_utc: string;
  server_engine: string;
  processing_duration_ms: number;
  statement: string;
}

export interface TextProvenance {
  input_mode: 'pasted_text' | 'file_upload';
  encoding_detected: 'utf-8' | 'utf-8-bom';
  bom_present: boolean;
  original_byte_length: number;
  original_bytes_sha256: string;
  normalized_representation_form: 'NFC';
  normalized_byte_length: number;
  normalized_representation_sha256: string;
  client_sha256?: string | null;
  matches_client_hash?: boolean | null;
  hash_integrity_status: 'VERIFIED' | 'MISMATCH' | 'UNVERIFIED';
  integrity_statement: string;
  user_supplied_metadata: TextUserSuppliedMetadata;
  server_processing_metadata: TextServerProcessingMetadata;
}

export interface TextStatistics {
  character_count: number;
  character_count_no_whitespace: number;
  normalized_character_count: number;
  word_count: number;
  unique_word_count: number;
  sentence_count: number;
  paragraph_count: number;
  line_count: number;
  average_word_length: number;
  average_words_per_sentence: number;
  lexical_diversity_ttr: number;
}

export interface UnicodeFindingItem {
  category:
    | 'zero_width'
    | 'bidi_control'
    | 'format_char'
    | 'invisible_separator'
    | 'mixed_script_token'
    | 'non_nfc_sequence'
    | 'nfkc_compatibility_variant';
  codepoint: string;
  unicode_name: string;
  offset: number;
  excerpt: string;
  explanation: string;
}

export interface ScriptDistributionItem {
  script: string;
  character_count: number;
  percentage: number;
}

export interface UnicodeAnalysis {
  is_nfc_normalized: boolean;
  is_nfkc_normalized: boolean;
  nfc_delta_chars: number;
  nfkc_delta_chars: number;
  invisible_char_count: number;
  bidi_control_count: number;
  mixed_script_token_count: number;
  total_suspicious_findings: number;
  findings: UnicodeFindingItem[];
  findings_truncated: boolean;
  script_distribution: ScriptDistributionItem[];
  method: string;
  limitations: string[];
}

export interface ControlAndWhitespaceAnalysis {
  control_char_count: number;
  control_char_samples: Array<{
    codepoint: string;
    name: string;
    offset: number;
  }>;
  line_ending_style: 'LF' | 'CRLF' | 'CR' | 'MIXED' | 'UNICODE_SEPARATOR' | 'NONE';
  lf_count: number;
  crlf_count: number;
  cr_count: number;
  unicode_line_separator_count: number;
  trailing_whitespace_lines: number;
  consecutive_multi_space_runs: number;
  non_standard_space_count: number;
  mixed_indentation_lines: number;
  anomalies: string[];
  method: string;
  limitations: string[];
}

export interface RepeatedPhraseItem {
  phrase: string;
  ngram_size: number;
  occurrences: number;
}

export interface StructuralConsistencyAnalysis {
  repeated_phrases: RepeatedPhraseItem[];
  duplicate_line_count: number;
  duplicate_lines_sample: string[];
  formatting_irregularities: string[];
  markup_or_code_patterns_detected: string[];
  quote_style: 'STRAIGHT_ONLY' | 'TYPOGRAPHIC_ONLY' | 'MIXED' | 'NONE';
  dash_style: 'ASCII_HYPHEN_ONLY' | 'UNICODE_DASH_ONLY' | 'MIXED' | 'NONE';
  line_length_mean: number;
  line_length_std: number;
  method: string;
  limitations: string[];
}

export interface ExtractedTimestampPattern {
  raw_text: string;
  pattern_type: 'iso8601' | 'written_date' | 'numeric_date' | 'time_of_day' | 'timezone_token';
  offset: number;
  timezone_indicator?: string | null;
  timezone_status: 'EXPLICIT_UTC_OR_OFFSET' | 'NAMED_ABBREVIATION_AMBIGUOUS' | 'NO_TIMEZONE';
  provenance_status: 'UNVERIFIED_TEXT_CLAIM';
}

export interface TimestampExtractionAnalysis {
  total_matches: number;
  matches: ExtractedTimestampPattern[];
  matches_truncated: boolean;
  method: string;
  limitations: string[];
}

export interface ExtractedUrlPattern {
  raw_text: string;
  kind: 'url' | 'domain';
  scheme?: string | null;
  domain: string;
  path?: string | null;
  is_punycode: boolean;
  has_non_ascii_domain: boolean;
  offset: number;
}

export interface UrlDomainExtractionAnalysis {
  total_matches: number;
  unique_domains: string[];
  matches: ExtractedUrlPattern[];
  matches_truncated: boolean;
  network_requests_performed: false;
  method: string;
  limitations: string[];
}

export interface LanguageIdentificationStatus {
  status: 'UNAVAILABLE' | 'AVAILABLE';
  detected_language?: string | null;
  confidence?: number | null;
  method: string;
  reason: string;
  limitations: string[];
}

export interface TextMethodologyEntry {
  domain: string;
  method: string;
  limitations: string[];
}

export interface TextForensicAssessment {
  status: 'COMPLETE' | 'REQUIRES_REVIEW';
  summary: string;
  key_observations: string[];
  review_triggers: string[];
  limitations: string[];
}

export interface TextForensicResult {
  success: true;
  application: string;
  module: 'text_forensics';
  analysis_id: string;
  provenance: TextProvenance;
  statistics: TextStatistics;
  unicode_analysis: UnicodeAnalysis;
  whitespace_and_controls: ControlAndWhitespaceAnalysis;
  structural_analysis: StructuralConsistencyAnalysis;
  timestamp_extraction: TimestampExtractionAnalysis;
  url_domain_extraction: UrlDomainExtractionAnalysis;
  language_identification: LanguageIdentificationStatus;
  methodology: TextMethodologyEntry[];
  assessment: TextForensicAssessment;
  disclosures: string[];
}

export interface EvidencePayloadItem {
  evidence_id: string;
  media_type: 'image' | 'video' | 'audio' | 'text';
  file_name: string;
  sha256: string;
  analysis_id?: string | null;
  image_analysis?: Record<string, unknown> | null;
  video_analysis?: VideoForensicResult | null;
  audio_analysis?: AudioForensicResult | null;
  text_analysis?: TextForensicResult | null;
}

export interface CrossModalCorrelateRequest {
  investigation_id?: string | null;
  evidence_items: EvidencePayloadItem[];
  time_sync_tolerance_ms?: number;
}

export interface ImageVideoCorrelation {
  image_evidence_id: string;
  video_evidence_id: string;
  image_filename: string;
  video_filename: string;
  image_perceptual_hash?: string | null;
  closest_frame_index?: number | null;
  closest_frame_timestamp?: string | null;
  closest_frame_timestamp_seconds?: number | null;
  candidate_frame_indices: number[];
  hamming_distance: number;
  visual_similarity_score: number;
  match_classification:
    | 'EXACT_HASH_MATCH'
    | 'SIMILARITY_CANDIDATE'
    | 'DISSIMILAR'
    | 'INCONCLUSIVE';
  dimension_comparison: {
    image_dimensions?: string;
    video_dimensions?: string;
    image_aspect_ratio?: number;
    video_aspect_ratio?: number;
    aspect_ratios_match?: boolean;
    exact_resolution_match?: boolean;
    [key: string]: unknown;
  };
  timestamp_comparison: {
    image_capture_timestamp?: string | null;
    video_container_timestamp?: string | null;
    [key: string]: unknown;
  };
  metadata_comparison: Record<string, unknown>;
  observations: string[];
  limitations: string[];
}

export interface EventAlignmentPair {
  video_cut_timestamp_seconds: number;
  audio_spike_timestamp_seconds: number;
  time_delta_ms: number;
  video_timestamp_formatted: string;
  audio_timestamp_formatted: string;
}

export interface VideoAudioCorrelation {
  video_evidence_id: string;
  audio_evidence_id: string;
  video_filename: string;
  audio_filename: string;
  is_embedded_track: boolean;
  has_shared_time_origin: boolean;
  tolerance_ms: number;
  total_video_scene_cuts: number;
  total_audio_spikes: number;
  matched_events_count: number;
  unmatched_video_cuts_count: number;
  unmatched_audio_spikes_count: number;
  synchronization_ratio: number;
  matched_pairs: EventAlignmentPair[];
  unmatched_video_cuts: number[];
  unmatched_audio_spikes: number[];
  duration_comparison: {
    video_duration_seconds?: number;
    audio_duration_seconds?: number;
    delta_seconds?: number;
    durations_match?: boolean;
    [key: string]: unknown;
  };
  correlation_status:
    | 'SYNCHRONIZED_CUTS_OBSERVED'
    | 'ASYNCHRONOUS_AUDIO_TRACK'
    | 'NO_SIGNIFICANT_TRANSITIONS'
    | 'INCONCLUSIVE';
  observations: string[];
  limitations: string[];
}

export interface ImageAudioCorrelation {
  image_evidence_id: string;
  audio_evidence_id: string;
  image_filename: string;
  audio_filename: string;
  correlation_scope: 'METADATA_AND_CHRONOLOGY_ONLY';
  temporal_containment: 'WITHIN_AUDIO_WINDOW' | 'OUTSIDE_AUDIO_WINDOW' | 'INCONCLUSIVE';
  time_delta_seconds?: number | null;
  device_congruence: 'CONGRUENT' | 'DIVERGENT' | 'UNKNOWN';
  observations: string[];
  limitations: string[];
}

export interface ChronologicalTimelineEntry {
  evidence_id: string;
  media_type: 'image' | 'video' | 'audio' | 'text';
  filename: string;
  event_type: 'point_in_time' | 'recording_interval' | 'text_note';
  timestamp_raw?: string | null;
  timestamp_utc?: string | null;
  timestamp_source: string;
  timezone_status: 'UTC_VERIFIED' | 'TIMEZONE_PRESERVED' | 'UNKNOWN_TIMEZONE' | 'MISSING';
  duration_seconds?: number | null;
  description: string;
}

export interface UnifiedAssessment {
  status: 'COMPLETE' | 'INCONCLUSIVE' | 'REQUIRES_REVIEW';
  evidence_count: number;
  modalities_present: string[];
  supporting_observations: string[];
  conflicting_observations: string[];
  inconclusive_observations: string[];
  executive_summary: string;
  overall_limitations: string[];
}

export interface CrossModalCorrelateResponse {
  success: true;
  application: string;
  module: 'cross_modal_forensics';
  correlation_id: string;
  investigation_id?: string | null;
  evidence_count: number;
  image_video_correlations: ImageVideoCorrelation[];
  video_audio_correlations: VideoAudioCorrelation[];
  image_audio_correlations: ImageAudioCorrelation[];
  chronological_timeline: ChronologicalTimelineEntry[];
  assessment: UnifiedAssessment;
  disclosures: string[];
  processing_duration_ms: number;
}

export interface EvidenceCompareRequest {
  investigation_id?: string | null;
  evidence_a: EvidencePayloadItem;
  evidence_b: EvidencePayloadItem;
  text_content_a?: string | null;
  text_content_b?: string | null;
  time_sync_tolerance_ms?: number;
}

export interface ComparisonIntegritySummary {
  sha256_a: string;
  sha256_b: string;
  sha256_equal: boolean;
  integrity_note: string;
}

export interface ComparisonMetadataDiff {
  attribute: string;
  value_a: string;
  value_b: string;
  relation: 'MATCH' | 'DIFFERENT' | 'UNAVAILABLE';
}

export interface EvidenceCompareResponse {
  success: true;
  application: string;
  module: 'evidence_comparison';
  comparison_id: string;
  investigation_id?: string | null;
  comparison_kind: 'IMAGE_IMAGE' | 'VIDEO_VIDEO' | 'AUDIO_AUDIO' | 'TEXT_TEXT' | 'CROSS_MODAL';
  status: 'MATCH_OBSERVED' | 'SIMILARITY_OBSERVED' | 'DIFFERENCES_OBSERVED' | 'INCONCLUSIVE';
  summary: string;
  evidence_a_id: string;
  evidence_b_id: string;
  evidence_a_filename: string;
  evidence_b_filename: string;
  media_type_a: EvidenceMediaType;
  media_type_b: EvidenceMediaType;
  integrity: ComparisonIntegritySummary;
  attribute_rows: ComparisonMetadataDiff[];
  metrics: Record<string, unknown>;
  observations: string[];
  what_it_establishes: string[];
  what_it_cannot_establish: string[];
  methodology: string[];
  limitations: string[];
  cross_modal_result?: CrossModalCorrelateResponse | null;
  processing_duration_ms: number;
}
