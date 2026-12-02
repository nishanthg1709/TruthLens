import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { ForensicApiError } from './api';
import { submitAudioForForensicAnalysis } from './audioAnalysisService';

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

function makeAudioResponse() {
  return {
    success: true,
    application: 'TruthLens',
    module: 'audio_forensics',
    analysis_id: 'aud_123456789abc',
    audio_properties: {
      filename: 'sample.wav',
      format: 'wav',
      codec: 'pcm_s16le',
      sample_rate: 44100,
      channels: 1,
      channel_layout: 'mono',
      bit_depth: 16,
      bit_rate_bps: 705600,
      duration_seconds: 5.0,
      duration_formatted: '00:05.00',
      size_bytes: 441000,
      size_readable: '441 KB',
      tags: {},
    },
    integrity: {
      sha256: 'a'.repeat(64),
      client_sha256: 'a'.repeat(64),
      matches_client_hash: true,
      integrity_status: 'VERIFIED',
      statement: 'Hash verified.',
    },
    waveform_analysis: {
      peak_amplitude: 0.6,
      peak_dbfs: -4.44,
      rms_amplitude: 0.42,
      rms_dbfs: -7.53,
      crest_factor_db: 3.09,
      dynamic_range_db: 85.5,
      clipping_sample_count: 0,
      clipping_percentage: 0.0,
      is_clipping_detected: false,
      silence_sample_count: 100,
      silence_percentage: 0.05,
      zero_crossing_rate: 0.02,
      downsampled_envelope: [0.1, 0.4, 0.6, 0.4, 0.1],
    },
    frequency_analysis: {
      spectral_centroid_hz: 440.0,
      spectral_rolloff_hz: 500.0,
      spectral_bandwidth_hz: 50.0,
      spectral_flatness: 0.001,
      dominant_frequency_hz: 440.0,
      frequency_bands: [
        {
          band_name: 'Mid',
          frequency_range_hz: [500.0, 2000.0],
          energy_percentage: 85.0,
          energy_dbfs: -10.0,
        },
      ],
      spectrum_envelope: [0.1, 0.8, 0.2],
    },
    temporal_analysis: {
      total_segments_evaluated: 5,
      active_segments_count: 5,
      silent_segments_count: 0,
      amplitude_spikes_detected: 0,
      max_step_delta_db: 1.2,
      max_step_delta_timestamp: null,
      segments: [],
      summary: 'Continuity nominal.',
    },
    quality_indicators: {
      noise_floor_dbfs: -89.94,
      channel_imbalance_db: null,
      channel_correlation: null,
      estimated_high_frequency_cutoff_hz: null,
      lossy_compression_heuristic: 'Wideband spectrum maintained.',
      distortion_risk: 'LOW',
      summary: 'Quality nominal.',
    },
    assessment: {
      status: 'COMPLETE',
      summary: 'Audio analysis complete.',
      clipping_detected: false,
      spikes_detected: 0,
      anomalies_detected: [],
      limitations: ['Acoustic metrics reflect physical waveform properties.'],
    },
    disclosures: ['No automated binary verdicts.'],
    processing_duration_ms: 125.5,
  };
}

test('requires a Firebase token before submitting audio', async () => {
  const file = new File([new Uint8Array([1, 2, 3])], 'sample.wav', { type: 'audio/wav' });

  await assert.rejects(
    async () => {
      await submitAudioForForensicAnalysis(file, 'http://127.0.0.1:8000', async () => null);
    },
    (err: unknown) => {
      assert(err instanceof ForensicApiError);
      assert.equal(err.code, 'AUTH_REQUIRED');
      return true;
    }
  );
});

test('handles token retrieval error safely', async () => {
  const file = new File([new Uint8Array([1, 2, 3])], 'sample.wav', { type: 'audio/wav' });

  await assert.rejects(
    async () => {
      await submitAudioForForensicAnalysis(file, 'http://127.0.0.1:8000', async () => {
        throw new Error('network down');
      });
    },
    (err: unknown) => {
      assert(err instanceof ForensicApiError);
      assert.equal(err.code, 'AUTHENTICATION_ERROR');
      return true;
    }
  );
});

test('submits audio with client sha256 and parses response', async () => {
  installWindowTimers();
  const file = new File([new Uint8Array([1, 2, 3])], 'sample.wav', { type: 'audio/wav' });
  let receivedAuth = '';
  let receivedForm: FormData | null = null;

  globalThis.fetch = (async (_url: string | URL | Request, init?: RequestInit) => {
    receivedAuth = (init?.headers as Record<string, string>)?.Authorization || '';
    receivedForm = init?.body as FormData;
    return new Response(JSON.stringify(makeAudioResponse()), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;

  const result = await submitAudioForForensicAnalysis(
    file,
    'http://127.0.0.1:8000',
    async () => 'fake-token',
    { clientSha256: 'a'.repeat(64) }
  );

  assert.equal(result.success, true);
  assert.equal(result.module, 'audio_forensics');
  assert.equal(result.audio_properties.format, 'wav');
  assert.equal(result.integrity.integrity_status, 'VERIFIED');
  assert.equal(receivedAuth, 'Bearer fake-token');
  assert(receivedForm !== null);
});

test('handles 401 session expiration error', async () => {
  installWindowTimers();
  const file = new File([new Uint8Array([1, 2, 3])], 'sample.wav', { type: 'audio/wav' });

  globalThis.fetch = (async () => {
    return new Response(JSON.stringify({ error: { message: 'token expired' } }), {
      status: 401,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;

  await assert.rejects(
    async () => {
      await submitAudioForForensicAnalysis(file, 'http://127.0.0.1:8000', async () => 'stale');
    },
    (err: unknown) => {
      assert(err instanceof ForensicApiError);
      assert.equal(err.code, 'AUTHENTICATION_ERROR');
      assert.equal(err.statusCode, 401);
      return true;
    }
  );
});

test('handles 413 payload too large error', async () => {
  installWindowTimers();
  const file = new File([new Uint8Array([1, 2, 3])], 'huge.wav', { type: 'audio/wav' });

  globalThis.fetch = (async () => {
    return new Response(
      JSON.stringify({
        success: false,
        error: { code: 'payload_too_large', message: 'The uploaded audio exceeds the configured size limit.' },
      }),
      {
        status: 413,
        headers: { 'Content-Type': 'application/json' },
      }
    );
  }) as typeof fetch;

  await assert.rejects(
    async () => {
      await submitAudioForForensicAnalysis(file, 'http://127.0.0.1:8000', async () => 'good');
    },
    (err: unknown) => {
      assert(err instanceof ForensicApiError);
      assert.equal(err.code, 'VALIDATION_ERROR');
      assert.equal(err.statusCode, 413);
      assert.equal(err.backendCode, 'payload_too_large');
      return true;
    }
  );
});

test('rejects malformed response lacking audio_forensics module', async () => {
  installWindowTimers();
  const file = new File([new Uint8Array([1, 2, 3])], 'sample.wav', { type: 'audio/wav' });

  globalThis.fetch = (async () => {
    return new Response(JSON.stringify({ success: true, module: 'other_forensics' }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;

  await assert.rejects(
    async () => {
      await submitAudioForForensicAnalysis(file, 'http://127.0.0.1:8000', async () => 'good');
    },
    (err: unknown) => {
      assert(err instanceof ForensicApiError);
      assert.equal(err.code, 'INVALID_RESPONSE');
      return true;
    }
  );
});
