import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { ForensicApiError } from './api';
import {
  buildEvidencePayloadItem,
  hasAttachedAnalysis,
  submitEvidenceComparison,
} from './comparisonService';
import { EvidenceItem, VideoForensicResult } from '../types/forensics';

const originalFetch = globalThis.fetch;
const originalWindow = globalThis.window;

afterEach(() => {
  globalThis.fetch = originalFetch;
  if (originalWindow) {
    globalThis.window = originalWindow;
  } else {
    Reflect.deleteProperty(globalThis, 'window');
  }
});

function installWindowTimers() {
  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    value: {
      setTimeout: globalThis.setTimeout.bind(globalThis),
      clearTimeout: globalThis.clearTimeout.bind(globalThis),
    },
  });
}

function makeVideoEvidence(id: string): EvidenceItem {
  const videoAnalysis: VideoForensicResult = {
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
      size_bytes: 50000,
      size_readable: '48.8 KB',
      has_audio: true,
      tags: {},
    },
    integrity: {
      sha256: id === 'EV-1' ? 'a'.repeat(64) : 'b'.repeat(64),
      integrity_status: 'VERIFIED',
      statement: 'Verified',
    },
    sampled_frames: [],
    temporal_analysis: {
      total_transitions_evaluated: 1,
      scene_cuts_detected: 0,
      frozen_intervals_detected: 0,
      average_frame_delta: 2.0,
      max_frame_delta: 4.0,
      transitions: [],
      summary: 'Nominal',
    },
    assessment: {
      status: 'COMPLETE',
      summary: 'OK',
      scene_transition_count: 0,
      frozen_frame_count: 0,
      duplicate_frame_count: 0,
      limitations: [],
    },
    disclosures: [],
  };

  return {
    id,
    investigationId: 'INV-1',
    fileName: `${id}.mp4`,
    mediaType: 'video',
    mimeType: 'video/mp4',
    fileSizeBytes: 50000,
    uploadedAt: new Date().toISOString(),
    sha256: id === 'EV-1' ? 'a'.repeat(64) : 'b'.repeat(64),
    hashOrigin: 'server_sha256',
    analysisStatus: 'Analyzed',
    videoAnalysis,
    notes: [],
    custodyLog: [],
  };
}

test('hasAttachedAnalysis and buildEvidencePayloadItem reject unanalyzed items', () => {
  const unanalyzed: EvidenceItem = {
    id: 'EV-RAW',
    investigationId: null,
    fileName: 'raw.jpg',
    mediaType: 'image',
    mimeType: 'image/jpeg',
    fileSizeBytes: 1200,
    uploadedAt: new Date().toISOString(),
    sha256: 'c'.repeat(64),
    hashOrigin: 'local_sha256',
    analysisStatus: 'Unanalyzed',
    notes: [],
    custodyLog: [],
  };

  assert.strictEqual(hasAttachedAnalysis(unanalyzed), false);
  assert.throws(
    () => buildEvidencePayloadItem(unanalyzed),
    (err: unknown) => err instanceof ForensicApiError && err.code === 'VALIDATION_ERROR'
  );

  const validVid = makeVideoEvidence('EV-1');
  assert.strictEqual(hasAttachedAnalysis(validVid), true);
  const payload = buildEvidencePayloadItem(validVid);
  assert.strictEqual(payload.media_type, 'video');
  assert.strictEqual(payload.evidence_id, 'EV-1');
});

test('submitEvidenceComparison rejects identical evidence IDs and missing tokens', async () => {
  const vidA = buildEvidencePayloadItem(makeVideoEvidence('EV-1'));

  await assert.rejects(
    () =>
      submitEvidenceComparison(
        { evidence_a: vidA, evidence_b: vidA },
        'http://127.0.0.1:8000',
        async () => 'token'
      ),
    (err: unknown) => err instanceof ForensicApiError && err.code === 'VALIDATION_ERROR'
  );

  const vidB = buildEvidencePayloadItem(makeVideoEvidence('EV-2'));
  await assert.rejects(
    () =>
      submitEvidenceComparison(
        { evidence_a: vidA, evidence_b: vidB },
        'http://127.0.0.1:8000',
        async () => null
      ),
    (err: unknown) => err instanceof ForensicApiError && err.code === 'AUTH_REQUIRED'
  );
});

test('submitEvidenceComparison sends auth request and validates response contract', async () => {
  installWindowTimers();
  const vidA = buildEvidencePayloadItem(makeVideoEvidence('EV-1'));
  const vidB = buildEvidencePayloadItem(makeVideoEvidence('EV-2'));

  globalThis.fetch = (async (_url: string | URL | Request, init?: RequestInit) => {
    const authHeader = (init?.headers as Record<string, string>)?.Authorization;
    assert.strictEqual(authHeader, 'Bearer valid-token');
    return new Response(
      JSON.stringify({
        success: true,
        application: 'TruthLens',
        module: 'evidence_comparison',
        comparison_id: 'cmp_123456789abc',
        comparison_kind: 'VIDEO_VIDEO',
        status: 'DIFFERENCES_OBSERVED',
        summary: 'Videos differ.',
        evidence_a_id: 'EV-1',
        evidence_b_id: 'EV-2',
        evidence_a_filename: 'EV-1.mp4',
        evidence_b_filename: 'EV-2.mp4',
        media_type_a: 'video',
        media_type_b: 'video',
        integrity: {
          sha256_a: 'a'.repeat(64),
          sha256_b: 'b'.repeat(64),
          sha256_equal: false,
          integrity_note: 'Digests differ.',
        },
        attribute_rows: [],
        metrics: {},
        observations: ['Durations differ.'],
        what_it_establishes: ['Stream differences.'],
        what_it_cannot_establish: ['Not authorship.'],
        methodology: ['Container comparison.'],
        limitations: ['Sampled frames only.'],
        processing_duration_ms: 3.1,
      }),
      { status: 200, headers: { 'Content-Type': 'application/json' } }
    );
  }) as typeof fetch;

  const res = await submitEvidenceComparison(
    { evidence_a: vidA, evidence_b: vidB },
    'http://127.0.0.1:8000',
    async () => 'valid-token'
  );

  assert.strictEqual(res.module, 'evidence_comparison');
  assert.strictEqual(res.comparison_kind, 'VIDEO_VIDEO');
  assert.strictEqual(res.status, 'DIFFERENCES_OBSERVED');

  // Reject malformed response
  globalThis.fetch = (async () =>
    new Response(JSON.stringify({ success: true, module: 'unexpected' }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })) as typeof fetch;

  await assert.rejects(
    () =>
      submitEvidenceComparison(
        { evidence_a: vidA, evidence_b: vidB },
        'http://127.0.0.1:8000',
        async () => 'valid-token'
      ),
    (err: unknown) => err instanceof ForensicApiError && err.code === 'INVALID_RESPONSE'
  );
});
