import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { ForensicApiError } from './api';
import { submitVideoForForensicAnalysis } from './videoAnalysisService';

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

function makeVideoResponse() {
  return {
    success: true,
    application: 'TruthLens',
    module: 'video_forensics',
    video_properties: {
      filename: 'sample.mp4',
      container_format: 'mov,mp4,m4a,3gp,3g2,mj2',
      format_long_name: 'QuickTime / MOV',
      video_codec: 'h264',
      video_codec_long_name: 'H.264 / AVC',
      resolution: '1920x1080',
      width: 1920,
      height: 1080,
      aspect_ratio: '16:9',
      duration_seconds: 10.5,
      duration_formatted: '00:10.50',
      fps: 30.0,
      frame_count: 315,
      bit_rate_bps: 1200000,
      size_bytes: 1572864,
      size_readable: '1.5 MB',
      has_audio: true,
      audio_codec: 'aac',
      audio_sample_rate: 48000,
      audio_channels: 2,
      tags: { encoder: 'Lavf' },
    },
    integrity: {
      sha256: 'a'.repeat(64),
      client_sha256: 'a'.repeat(64),
      matches_client_hash: true,
      integrity_status: 'VERIFIED',
      statement: 'Hash verified.',
    },
    sampled_frames: [
      {
        frame_index: 0,
        timestamp_seconds: 0.5,
        timestamp_formatted: '00:00.50',
        thumbnail_data_url: 'data:image/jpeg;base64,abc',
        mean_luminance: 128.0,
        contrast_std: 45.0,
        dynamic_range: [10, 240],
        color_balance: { r: 120.0, g: 130.0, b: 125.0 },
        perceptual_hash: '1234567890abcdef',
        is_duplicate_of_index: null,
      },
    ],
    temporal_analysis: {
      total_transitions_evaluated: 0,
      scene_cuts_detected: 0,
      frozen_intervals_detected: 0,
      average_frame_delta: 0.0,
      max_frame_delta: 0.0,
      max_frame_delta_timestamp: null,
      transitions: [],
      summary: 'Evaluation completed.',
    },
    assessment: {
      status: 'COMPLETE',
      summary: 'Video analysis complete.',
      scene_transition_count: 0,
      frozen_frame_count: 0,
      duplicate_frame_count: 0,
      limitations: ['Sampling limitations apply.'],
    },
    disclosures: ['No automated binary verdicts.'],
  };
}

test('requires a Firebase token before submitting video', async () => {
  const file = new File([new Uint8Array([1, 2, 3])], 'sample.mp4', { type: 'video/mp4' });

  await assert.rejects(
    async () => {
      await submitVideoForForensicAnalysis(
        file,
        'http://localhost:8000',
        async () => null
      );
    },
    (err: unknown) => {
      assert(err instanceof ForensicApiError);
      assert.strictEqual(err.code, 'AUTH_REQUIRED');
      return true;
    }
  );
});

test('submits valid video and receives structured forensic result', async () => {
  installWindowTimers();
  const file = new File([new Uint8Array([1, 2, 3, 4])], 'sample.mp4', { type: 'video/mp4' });
  const mockPayload = makeVideoResponse();

  globalThis.fetch = async () => {
    return new Response(JSON.stringify(mockPayload), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  };

  const result = await submitVideoForForensicAnalysis(
    file,
    'http://localhost:8000',
    async () => 'mock-token',
    { clientSha256: 'a'.repeat(64), sampleCount: 6 }
  );

  assert.strictEqual(result.success, true);
  assert.strictEqual(result.module, 'video_forensics');
  assert.strictEqual(result.video_properties.video_codec, 'h264');
  assert.strictEqual(result.integrity.integrity_status, 'VERIFIED');
  assert.strictEqual(result.sampled_frames.length, 1);
  assert.strictEqual(result.assessment.status, 'COMPLETE');
});

test('parses backend error envelope on 400 validation error', async () => {
  installWindowTimers();
  const file = new File([new Uint8Array([1, 2])], 'corrupt.mp4', { type: 'video/mp4' });

  globalThis.fetch = async () => {
    return new Response(
      JSON.stringify({
        success: false,
        error: {
          code: 'corrupt_video',
          message: 'Invalid or corrupted video container.',
        },
      }),
      {
        status: 400,
        headers: { 'Content-Type': 'application/json' },
      }
    );
  };

  await assert.rejects(
    async () => {
      await submitVideoForForensicAnalysis(
        file,
        'http://localhost:8000',
        async () => 'mock-token'
      );
    },
    (err: unknown) => {
      assert(err instanceof ForensicApiError);
      assert.strictEqual(err.code, 'VALIDATION_ERROR');
      assert.strictEqual(err.statusCode, 400);
      assert.strictEqual(err.backendCode, 'corrupt_video');
      assert.strictEqual(err.message, 'Invalid or corrupted video container.');
      return true;
    }
  );
});

test('distinguishes 413 payload too large errors', async () => {
  installWindowTimers();
  const file = new File([new Uint8Array([1, 2])], 'large.mp4', { type: 'video/mp4' });

  globalThis.fetch = async () => {
    return new Response(
      JSON.stringify({
        success: false,
        error: {
          code: 'payload_too_large',
          message: 'The uploaded file exceeds the configured size limit.',
        },
      }),
      {
        status: 413,
        headers: { 'Content-Type': 'application/json' },
      }
    );
  };

  await assert.rejects(
    async () => {
      await submitVideoForForensicAnalysis(
        file,
        'http://localhost:8000',
        async () => 'mock-token'
      );
    },
    (err: unknown) => {
      assert(err instanceof ForensicApiError);
      assert.strictEqual(err.code, 'VALIDATION_ERROR');
      assert.strictEqual(err.statusCode, 413);
      assert.strictEqual(err.backendCode, 'payload_too_large');
      return true;
    }
  );
});

test('rejects malformed non-JSON or invalid schema response', async () => {
  installWindowTimers();
  const file = new File([new Uint8Array([1, 2])], 'sample.mp4', { type: 'video/mp4' });

  globalThis.fetch = async () => {
    return new Response(JSON.stringify({ success: false }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  };

  await assert.rejects(
    async () => {
      await submitVideoForForensicAnalysis(
        file,
        'http://localhost:8000',
        async () => 'mock-token'
      );
    },
    (err: unknown) => {
      assert(err instanceof ForensicApiError);
      assert.strictEqual(err.code, 'INVALID_RESPONSE');
      return true;
    }
  );
});
