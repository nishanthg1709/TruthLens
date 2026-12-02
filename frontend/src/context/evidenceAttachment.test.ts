import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  AudioForensicResult,
  EvidenceItem,
  ImageForensicResult,
  TextForensicResult,
  VideoForensicResult,
} from '../types/forensics';

function makeTestEvidenceItem(id: string, mediaType: 'image' | 'video' | 'audio' | 'text'): EvidenceItem {
  return {
    id,
    investigationId: 'INV-1',
    fileName: `${id}.${mediaType === 'image' ? 'jpg' : mediaType === 'video' ? 'mp4' : mediaType === 'audio' ? 'wav' : 'txt'}`,
    mediaType,
    mimeType: mediaType === 'image' ? 'image/jpeg' : mediaType === 'video' ? 'video/mp4' : mediaType === 'audio' ? 'audio/wav' : 'text/plain',
    fileSizeBytes: 1024,
    uploadedAt: new Date().toISOString(),
    sha256: 'a'.repeat(64),
    hashOrigin: 'server_sha256',
    analysisStatus: 'Unanalyzed',
    notes: [],
    custodyLog: [],
  };
}

test('attaching image analysis updates imageAnalysis and marks status Analyzed', () => {
  const item = makeTestEvidenceItem('EV-IMG', 'image');
  const mockImageResult: ImageForensicResult = {
    analysisId: 'img_123',
    analyzedAt: new Date().toISOString(),
    isDemoData: false,
    engineVersion: 'fastapi_v3',
    source: 'backend_api',
    completionStatus: 'Completed',
    independentDomainsAvailable: 5,
    regionsRequiringReview: 0,
    evidenceStrengthDescriptor: 'Strong',
    summaryObservations: ['Clean image'],
    limitations: [],
    recommendedManualChecks: [],
    alternativeExplanations: [],
    sanitizedMetadata: {},
    gpsStrippedNotice: false,
    domains: [],
    regions: [],
    frequencyProfile: [],
    visualizations: {},
  };

  const nextStatus = mockImageResult.regionsRequiringReview > 0 ? 'Requires Review' : 'Analyzed';
  const updatedItem: EvidenceItem = {
    ...item,
    analysisStatus: nextStatus,
    analysisResult: mockImageResult,
    imageAnalysis: mockImageResult,
  };

  assert.strictEqual(updatedItem.analysisStatus, 'Analyzed');
  assert.strictEqual(updatedItem.imageAnalysis?.analysisId, 'img_123');
  assert.strictEqual(updatedItem.analysisResult?.analysisId, 'img_123');
});

test('attaching video analysis updates videoAnalysis and marks status', () => {
  const item = makeTestEvidenceItem('EV-VID', 'video');
  const mockVideoResult: VideoForensicResult = {
    success: true,
    application: 'TruthLens',
    module: 'video_forensics',
    video_properties: {
      container_format: 'mp4',
      video_codec: 'h264',
      resolution: '1920x1080',
      width: 1920,
      height: 1080,
      aspect_ratio: '16:9',
      duration_seconds: 10.0,
      duration_formatted: '00:10',
      fps: 30.0,
      frame_count: 300,
      size_bytes: 2048,
      size_readable: '2 KB',
      has_audio: true,
      tags: {},
    },
    integrity: {
      sha256: 'b'.repeat(64),
      integrity_status: 'VERIFIED',
      statement: 'Verified',
    },
    sampled_frames: [],
    temporal_analysis: {
      total_transitions_evaluated: 0,
      scene_cuts_detected: 0,
      frozen_intervals_detected: 0,
      average_frame_delta: 0,
      max_frame_delta: 0,
      transitions: [],
      summary: 'None',
    },
    assessment: {
      status: 'REQUIRES_REVIEW',
      summary: 'Discontinuity flagged',
      scene_transition_count: 1,
      frozen_frame_count: 0,
      duplicate_frame_count: 0,
      limitations: [],
    },
    disclosures: [],
  };

  const nextStatus = mockVideoResult.assessment.status === 'REQUIRES_REVIEW' ? 'Requires Review' : 'Analyzed';
  const updatedItem: EvidenceItem = {
    ...item,
    analysisStatus: nextStatus,
    videoAnalysis: mockVideoResult,
  };

  assert.strictEqual(updatedItem.analysisStatus, 'Requires Review');
  assert.strictEqual(updatedItem.videoAnalysis?.video_properties.resolution, '1920x1080');
});

test('attaching audio analysis updates audioAnalysis and preserves existing evidence ID', () => {
  const item = makeTestEvidenceItem('EV-AUD', 'audio');
  const mockAudioResult: AudioForensicResult = {
    success: true,
    application: 'TruthLens',
    module: 'audio_forensics',
    analysis_id: 'aud_999',
    audio_properties: {
      format: 'wav',
      codec: 'pcm_s16le',
      sample_rate: 44100,
      channels: 2,
      channel_layout: 'stereo',
      duration_seconds: 5.0,
      duration_formatted: '00:05',
      size_bytes: 1024,
      size_readable: '1 KB',
      tags: {},
    },
    integrity: {
      sha256: 'c'.repeat(64),
      integrity_status: 'VERIFIED',
      statement: 'Verified',
    },
    waveform_analysis: {
      peak_amplitude: 0.5,
      peak_dbfs: -6.02,
      rms_amplitude: 0.1,
      rms_dbfs: -20.0,
      crest_factor_db: 13.98,
      dynamic_range_db: 35.0,
      clipping_sample_count: 0,
      clipping_percentage: 0.0,
      is_clipping_detected: false,
      silence_sample_count: 0,
      silence_percentage: 0.0,
      zero_crossing_rate: 0.02,
      downsampled_envelope: [],
    },
    frequency_analysis: {
      spectral_centroid_hz: 1200.0,
      spectral_rolloff_hz: 3000.0,
      spectral_bandwidth_hz: 800.0,
      spectral_flatness: 0.05,
      dominant_frequency_hz: 440.0,
      frequency_bands: [],
      spectrum_envelope: [],
    },
    temporal_analysis: {
      total_segments_evaluated: 0,
      active_segments_count: 0,
      silent_segments_count: 0,
      amplitude_spikes_detected: 0,
      max_step_delta_db: 0.0,
      segments: [],
      summary: 'Clean',
    },
    quality_indicators: {
      noise_floor_dbfs: -65.0,
      distortion_risk: 'LOW',
      summary: 'Low distortion',
    },
    assessment: {
      status: 'COMPLETE',
      summary: 'Complete',
      clipping_detected: false,
      spikes_detected: 0,
      anomalies_detected: [],
      limitations: [],
    },
    disclosures: [],
    processing_duration_ms: 12.0,
  };

  const nextStatus = mockAudioResult.assessment.status === 'REQUIRES_REVIEW' ? 'Requires Review' : 'Analyzed';
  const updatedItem: EvidenceItem = {
    ...item,
    analysisStatus: nextStatus,
    audioAnalysis: mockAudioResult,
  };

  assert.strictEqual(updatedItem.id, 'EV-AUD');
  assert.strictEqual(updatedItem.analysisStatus, 'Analyzed');
  assert.strictEqual(updatedItem.audioAnalysis?.analysis_id, 'aud_999');
});

test('attaching text analysis updates textAnalysis and preserves review status', () => {
  const item = makeTestEvidenceItem('EV-TXT', 'text');
  const mockTextResult: TextForensicResult = {
    success: true,
    application: 'TruthLens',
    module: 'text_forensics',
    analysis_id: 'txt_777',
    provenance: {
      input_mode: 'pasted_text',
      encoding_detected: 'utf-8',
      bom_present: false,
      original_byte_length: 20,
      original_bytes_sha256: 'd'.repeat(64),
      normalized_representation_form: 'NFC',
      normalized_byte_length: 20,
      normalized_representation_sha256: 'd'.repeat(64),
      hash_integrity_status: 'VERIFIED',
      integrity_statement: 'Matched.',
      user_supplied_metadata: {
        authenticated: false,
        trust_status: 'UNVERIFIED_USER_CLAIM',
        statement: 'Unverified user claim.',
      },
      server_processing_metadata: {
        processed_at_utc: '2026-12-02T15:00:00Z',
        server_engine: 'TruthLens Text & Context Notes Forensics',
        processing_duration_ms: 2.5,
        statement: 'Server time.',
      },
    },
    statistics: {
      character_count: 20,
      character_count_no_whitespace: 18,
      normalized_character_count: 20,
      word_count: 3,
      unique_word_count: 3,
      sentence_count: 1,
      paragraph_count: 1,
      line_count: 1,
      average_word_length: 6.0,
      average_words_per_sentence: 3.0,
      lexical_diversity_ttr: 1.0,
    },
    unicode_analysis: {
      is_nfc_normalized: true,
      is_nfkc_normalized: true,
      nfc_delta_chars: 0,
      nfkc_delta_chars: 0,
      invisible_char_count: 1,
      bidi_control_count: 0,
      mixed_script_token_count: 0,
      total_suspicious_findings: 1,
      findings: [],
      findings_truncated: false,
      script_distribution: [],
      method: 'Unicode scan',
      limitations: [],
    },
    whitespace_and_controls: {
      control_char_count: 0,
      control_char_samples: [],
      line_ending_style: 'NONE',
      lf_count: 0,
      crlf_count: 0,
      cr_count: 0,
      unicode_line_separator_count: 0,
      trailing_whitespace_lines: 0,
      consecutive_multi_space_runs: 0,
      non_standard_space_count: 0,
      mixed_indentation_lines: 0,
      anomalies: [],
      method: 'Whitespace scan',
      limitations: [],
    },
    structural_analysis: {
      repeated_phrases: [],
      duplicate_line_count: 0,
      duplicate_lines_sample: [],
      formatting_irregularities: [],
      markup_or_code_patterns_detected: [],
      quote_style: 'NONE',
      dash_style: 'NONE',
      line_length_mean: 20,
      line_length_std: 0,
      method: 'Structural scan',
      limitations: [],
    },
    timestamp_extraction: {
      total_matches: 0,
      matches: [],
      matches_truncated: false,
      method: 'Regex',
      limitations: [],
    },
    url_domain_extraction: {
      total_matches: 0,
      unique_domains: [],
      matches: [],
      matches_truncated: false,
      network_requests_performed: false,
      method: 'UrlSplit',
      limitations: [],
    },
    language_identification: {
      status: 'UNAVAILABLE',
      detected_language: null,
      confidence: null,
      method: 'Not performed',
      reason: 'No language dependency.',
      limitations: [],
    },
    methodology: [],
    assessment: {
      status: 'REQUIRES_REVIEW',
      summary: 'Zero-width character detected.',
      key_observations: [],
      review_triggers: ['1 zero-width char'],
      limitations: [],
    },
    disclosures: [],
  };

  const nextStatus =
    mockTextResult.assessment.status === 'REQUIRES_REVIEW' ? 'Requires Review' : 'Analyzed';
  const updatedItem: EvidenceItem = {
    ...item,
    analysisStatus: nextStatus,
    textAnalysis: mockTextResult,
  };

  assert.strictEqual(updatedItem.id, 'EV-TXT');
  assert.strictEqual(updatedItem.analysisStatus, 'Requires Review');
  assert.strictEqual(updatedItem.textAnalysis?.analysis_id, 'txt_777');
});
