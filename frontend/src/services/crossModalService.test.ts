import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { ForensicApiError } from './api';
import { submitCrossModalCorrelation } from './crossModalService';
import { CrossModalCorrelateRequest, CrossModalCorrelateResponse } from '../types/forensics';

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

function makeCrossModalResponse(): CrossModalCorrelateResponse {
  return {
    success: true,
    application: 'TruthLens',
    module: 'cross_modal_forensics',
    correlation_id: 'cmc_123456789abc',
    investigation_id: 'INV-TEST-01',
    evidence_count: 2,
    image_video_correlations: [
      {
        image_evidence_id: 'EV-1',
        video_evidence_id: 'EV-2',
        image_filename: 'scene.jpg',
        video_filename: 'recording.mp4',
        closest_frame_index: 0,
        closest_frame_timestamp: '00:00.0',
        closest_frame_timestamp_seconds: 0.0,
        candidate_frame_indices: [0],
        hamming_distance: 0,
        visual_similarity_score: 1.0,
        match_classification: 'EXACT_HASH_MATCH',
        dimension_comparison: {
          image_dimensions: '1920x1080',
          video_dimensions: '1920x1080',
          aspect_ratios_match: true,
          exact_resolution_match: true,
        },
        timestamp_comparison: {},
        metadata_comparison: {},
        observations: ['Exact perceptual match found with frame #0.'],
        limitations: ['Only sampled frames evaluated.'],
      },
    ],
    video_audio_correlations: [],
    image_audio_correlations: [],
    chronological_timeline: [
      {
        evidence_id: 'EV-1',
        media_type: 'image',
        filename: 'scene.jpg',
        event_type: 'point_in_time',
        timestamp_utc: '2026-05-10T14:30:00Z',
        timestamp_source: 'EXIF:capture_datetime',
        timezone_status: 'UTC_VERIFIED',
        description: 'Image capture',
      },
    ],
    assessment: {
      status: 'COMPLETE',
      evidence_count: 2,
      modalities_present: ['image', 'video'],
      supporting_observations: ['Exact visual match between photo and video frame #0.'],
      conflicting_observations: [],
      inconclusive_observations: [],
      executive_summary: 'Cross-modal correlation completed with supporting observations.',
      overall_limitations: ['Individual forensic conclusions remain independent.'],
    },
    disclosures: ['Correlation evaluates supplied forensic payloads.'],
    processing_duration_ms: 18.5,
  };
}

const dummyRequest: CrossModalCorrelateRequest = {
  investigation_id: 'INV-TEST-01',
  evidence_items: [
    {
      evidence_id: 'EV-1',
      media_type: 'image',
      file_name: 'scene.jpg',
      sha256: 'a'.repeat(64),
      image_analysis: { format: 'JPEG' },
    },
    {
      evidence_id: 'EV-2',
      media_type: 'video',
      file_name: 'recording.mp4',
      sha256: 'b'.repeat(64),
      video_analysis: null,
    },
  ],
};

test('requires a Firebase token before submitting correlation', async () => {
  installWindowTimers();
  await assert.rejects(
    async () => {
      await submitCrossModalCorrelation(
        dummyRequest,
        'http://localhost:8000',
        async () => null
      );
    },
    (err: unknown) => {
      assert.ok(err instanceof ForensicApiError);
      assert.strictEqual(err.code, 'AUTH_REQUIRED');
      return true;
    }
  );
});

test('handles token retrieval error safely', async () => {
  installWindowTimers();
  await assert.rejects(
    async () => {
      await submitCrossModalCorrelation(
        dummyRequest,
        'http://localhost:8000',
        async () => {
          throw new Error('Token error');
        }
      );
    },
    (err: unknown) => {
      assert.ok(err instanceof ForensicApiError);
      assert.strictEqual(err.code, 'AUTHENTICATION_ERROR');
      return true;
    }
  );
});

test('submits correlation request and parses structured response', async () => {
  installWindowTimers();
  const mockResp = makeCrossModalResponse();

  globalThis.fetch = async (input, init) => {
    assert.strictEqual(String(input), 'http://127.0.0.1:8000/api/v1/cross-modal/correlate');
    const headers = init?.headers as Record<string, string>;
    assert.strictEqual(headers.Authorization, 'Bearer token-123');
    assert.strictEqual(headers['Content-Type'], 'application/json');
    return new Response(JSON.stringify(mockResp), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  };

  const result = await submitCrossModalCorrelation(
    dummyRequest,
    'http://127.0.0.1:8000',
    async () => 'token-123'
  );

  assert.strictEqual(result.success, true);
  assert.strictEqual(result.module, 'cross_modal_forensics');
  assert.strictEqual(result.correlation_id, 'cmc_123456789abc');
  assert.strictEqual(result.image_video_correlations[0].match_classification, 'EXACT_HASH_MATCH');
});

test('handles 401 session expiration error', async () => {
  installWindowTimers();
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: 'Token expired' }), {
      status: 401,
      headers: { 'Content-Type': 'application/json' },
    });

  await assert.rejects(
    async () => {
      await submitCrossModalCorrelation(
        dummyRequest,
        'http://localhost:8000',
        async () => 'expired-token'
      );
    },
    (err: unknown) => {
      assert.ok(err instanceof ForensicApiError);
      assert.strictEqual(err.code, 'AUTHENTICATION_ERROR');
      assert.strictEqual(err.statusCode, 401);
      return true;
    }
  );
});

test('handles 400 validation error with backend detail', async () => {
  installWindowTimers();
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({
        error: {
          code: 'request_validation_error',
          message: 'All evidence_items must have unique evidence_id values.',
        },
      }),
      {
        status: 400,
        headers: { 'Content-Type': 'application/json' },
      }
    );

  await assert.rejects(
    async () => {
      await submitCrossModalCorrelation(
        dummyRequest,
        'http://localhost:8000',
        async () => 'token-123'
      );
    },
    (err: unknown) => {
      assert.ok(err instanceof ForensicApiError);
      assert.strictEqual(err.code, 'VALIDATION_ERROR');
      assert.strictEqual(err.statusCode, 400);
      assert.ok(err.message.includes('unique evidence_id'));
      return true;
    }
  );
});

test('rejects malformed response lacking cross_modal_forensics module', async () => {
  installWindowTimers();
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({
        success: true,
        module: 'wrong_module',
      }),
      {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }
    );

  await assert.rejects(
    async () => {
      await submitCrossModalCorrelation(
        dummyRequest,
        'http://localhost:8000',
        async () => 'token-123'
      );
    },
    (err: unknown) => {
      assert.ok(err instanceof ForensicApiError);
      assert.strictEqual(err.code, 'INVALID_RESPONSE');
      return true;
    }
  );
});
