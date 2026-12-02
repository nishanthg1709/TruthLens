import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { ForensicApiError } from './api';
import {
  normalizeBackendAnalysisResponse,
  submitImageForForensicAnalysis,
} from './imageAnalysisService';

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

function makeAnalysisResponse() {
  return {
    success: true,
    image_properties: {
      filename: 'sample.jpg',
      format: 'JPEG',
      width: 20,
      height: 10,
      size_readable: '1 KB',
    },
    sha256: 'a'.repeat(64),
    analyses: [
      { name: 'metadata', status: 'completed', metrics: {}, details: {}, observations: [] },
      { name: 'ela', status: 'completed', metrics: {}, details: {}, observations: [] },
      { name: 'noise', status: 'completed', metrics: {}, details: {}, observations: [] },
      {
        name: 'frequency',
        status: 'insufficient_data',
        metrics: {},
        details: {},
        observations: [],
      },
      {
        name: 'regional',
        status: 'completed',
        metrics: {},
        details: {
          regional_anomalies: [
            { row: 0, col: 0, variation_level: 'nominal', summary: 'Region one' },
          ],
        },
        observations: [],
      },
      {
        name: 'synthesis',
        status: 'completed',
        metrics: {},
        details: {
          evidence_summary: {
            relationship: 'consistent',
            synthesis_statement: 'No single module establishes authenticity.',
          },
        },
        observations: [],
      },
    ],
    assessment: {
      status: 'COMPLETE',
      summary: 'Analysis completed.',
      limitations: ['Automated analysis is not conclusive proof.'],
    },
  };
}

test('submits multipart file and preserves module availability distinctions', async () => {
  installWindowTimers();
  const file = new File([new Uint8Array([1, 2, 3])], 'sample.jpg', { type: 'image/jpeg' });
  let requestUrl = '';
  let requestInit: RequestInit | undefined;
  globalThis.fetch = async (input, init) => {
    requestUrl = String(input);
    requestInit = init;
    return new Response(JSON.stringify(makeAnalysisResponse()), { status: 200 });
  };

  const result = await submitImageForForensicAnalysis(
    file,
    'http://localhost:8000/',
    async () => 'verified-test-token'
  );

  assert.equal(requestUrl, 'http://localhost:8000/api/v1/analyze');
  assert.equal(requestInit?.method, 'POST');
  assert.equal(new Headers(requestInit?.headers).get('authorization'), 'Bearer verified-test-token');
  assert.ok(requestInit?.body instanceof FormData);
  const uploadedFile = (requestInit?.body as FormData).get('file');
  assert.ok(uploadedFile instanceof File);
  assert.equal(uploadedFile.name, 'sample.jpg');
  assert.equal(result.completionStatus, 'Partial');
  assert.equal(result.assessmentStatus, 'COMPLETE');
  assert.equal(result.domains.find((domain) => domain.domainKey === 'metadata')?.status, 'Available');
  assert.equal(result.domains.find((domain) => domain.domainKey === 'compression')?.status, 'Available');
  assert.equal(result.domains.find((domain) => domain.domainKey === 'noise')?.status, 'Available');
  assert.equal(result.domains.find((domain) => domain.domainKey === 'frequency')?.status, 'Inconclusive');
  assert.equal(result.domains.find((domain) => domain.domainKey === 'spatial')?.status, 'Available');
  assert.equal(result.synthesis?.status, 'Available');
  assert.equal(result.regionsAnalyzed, 1);
  assert.equal(result.modelStatus?.status, 'unknown');
});

test('preserves unavailable, limited, and failed module results', () => {
  const raw = makeAnalysisResponse();
  raw.analyses[1].status = 'unavailable';
  raw.analyses[2].status = 'skipped';
  raw.analyses[4].status = 'failed';

  const result = normalizeBackendAnalysisResponse(raw);

  assert.equal(result.domains.find((domain) => domain.domainKey === 'compression')?.status, 'Not Available');
  assert.equal(result.domains.find((domain) => domain.domainKey === 'noise')?.status, 'Limited');
  assert.equal(result.domains.find((domain) => domain.domainKey === 'spatial')?.status, 'Failed');
  assert.equal(result.synthesis?.status, 'Available');
  assert.equal(result.completionStatus, 'Partial');
});

test('parses the backend structured error envelope and preserves its code and HTTP status', async () => {
  installWindowTimers();
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({
        success: false,
        error: { code: 'invalid_image', message: 'The uploaded file is not a supported image.' },
      }),
      { status: 400 }
    );

  await assert.rejects(
    submitImageForForensicAnalysis(
      new File([new Uint8Array([1])], 'bad.jpg', { type: 'image/jpeg' }),
      'http://localhost:8000',
      async () => 'verified-test-token'
    ),
    (error: unknown) =>
      error instanceof ForensicApiError &&
      error.code === 'VALIDATION_ERROR' &&
      error.backendCode === 'invalid_image' &&
      error.statusCode === 400 &&
      error.message === 'The uploaded file is not a supported image.'
  );
});

test('preserves legacy FastAPI detail validation errors', async () => {
  installWindowTimers();
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({ detail: [{ loc: ['body', 'file'], msg: 'Field required' }] }),
      { status: 422 }
    );

  await assert.rejects(
    submitImageForForensicAnalysis(
      new File([new Uint8Array([1])], 'sample.jpg', { type: 'image/jpeg' }),
      'http://localhost:8000',
      async () => 'verified-test-token'
    ),
    (error: unknown) =>
      error instanceof ForensicApiError &&
      error.code === 'VALIDATION_ERROR' &&
      error.statusCode === 422 &&
      error.message === 'Field required'
  );
});

test('rejects malformed success payloads rather than fabricating a result', () => {
  assert.throws(
    () => normalizeBackendAnalysisResponse({ success: true, analyses: [] }),
    (error: unknown) => error instanceof ForensicApiError && error.code === 'INVALID_RESPONSE'
  );
});

test('reports network and timeout failures with distinct error codes', async () => {
  installWindowTimers();
  globalThis.fetch = async () => {
    throw new TypeError('network failure');
  };
  await assert.rejects(
    submitImageForForensicAnalysis(
      new File([new Uint8Array([1])], 'sample.jpg', { type: 'image/jpeg' }),
      'http://localhost:8000',
      async () => 'verified-test-token'
    ),
    (error: unknown) => error instanceof ForensicApiError && error.code === 'NETWORK_ERROR'
  );

  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    value: {
      setTimeout: (callback: TimerHandler) => {
        if (typeof callback === 'function') callback();
        return 1;
      },
      clearTimeout: () => undefined,
    },
  });
  globalThis.fetch = async () => {
    throw new DOMException('Request aborted', 'AbortError');
  };
  await assert.rejects(
    submitImageForForensicAnalysis(
      new File([new Uint8Array([1])], 'sample.jpg', { type: 'image/jpeg' }),
      'http://localhost:8000',
      async () => 'verified-test-token'
    ),
    (error: unknown) => error instanceof ForensicApiError && error.code === 'TIMEOUT'
  );
});

test('requires a Firebase token before making a request', async () => {
  let fetchCalled = false;
  globalThis.fetch = async () => {
    fetchCalled = true;
    return new Response('{}', { status: 200 });
  };

  await assert.rejects(
    submitImageForForensicAnalysis(
      new File([new Uint8Array([1])], 'sample.jpg', { type: 'image/jpeg' }),
      'http://localhost:8000',
      async () => null
    ),
    (error: unknown) => error instanceof ForensicApiError && error.code === 'AUTH_REQUIRED'
  );
  assert.equal(fetchCalled, false);
});

test('rejects an unapproved destination before token retrieval or upload', async () => {
  let fetchCalled = false;
  let tokenRequested = false;
  globalThis.fetch = async () => {
    fetchCalled = true;
    return new Response('{}', { status: 200 });
  };

  await assert.rejects(
    submitImageForForensicAnalysis(
      new File([new Uint8Array([1])], 'sample.jpg', { type: 'image/jpeg' }),
      'https://unapproved.example.test',
      async () => {
        tokenRequested = true;
        return 'should-not-be-requested';
      }
    ),
    (error: unknown) => error instanceof ForensicApiError && error.code === 'INVALID_RESPONSE'
  );
  assert.equal(tokenRequested, false);
  assert.equal(fetchCalled, false);
});

test('distinguishes HTTP 401 and 403 from other client errors', async () => {
  installWindowTimers();
  for (const [statusCode, expectedCode] of [
    [401, 'AUTHENTICATION_ERROR'],
    [403, 'FORBIDDEN'],
  ] as const) {
    globalThis.fetch = async () =>
      new Response(
        JSON.stringify({
          success: false,
          error: { code: 'http_error', message: 'Request denied.' },
        }),
        { status: statusCode }
      );

    await assert.rejects(
      submitImageForForensicAnalysis(
        new File([new Uint8Array([1])], 'sample.jpg', { type: 'image/jpeg' }),
        'http://localhost:8000',
        async () => 'verified-test-token'
      ),
      (error: unknown) =>
        error instanceof ForensicApiError &&
        error.code === expectedCode &&
        error.statusCode === statusCode
    );
  }
});

test('extracts visualizations, frequency profile, and sanitizes GPS from metadata', () => {
  const raw = {
    ...makeAnalysisResponse(),
    analyses: [
      {
        name: 'metadata',
        status: 'completed',
        metrics: { camera_make: 'Canon', camera_model: 'EOS R5' },
        details: {
          camera_make: 'Canon',
          camera_model: 'EOS R5',
          gps_latitude: '37.7749 N',
          gps_longitude: '122.4194 W',
          altitude: 45.2,
        },
        observations: ['Camera model identified.'],
      },
      {
        name: 'ela',
        status: 'completed',
        metrics: { mean_difference: 3.45 },
        details: {
          difference_image_data_url: 'data:image/png;base64,elaMockData',
        },
        observations: ['ELA computed.'],
      },
      {
        name: 'noise',
        status: 'completed',
        metrics: { residual_std: 1.25 },
        details: {
          visualization_data_url: 'data:image/png;base64,noiseMockData',
        },
        observations: ['Noise residual computed.'],
      },
      {
        name: 'frequency',
        status: 'completed',
        metrics: { spectral_centroid: 0.35 },
        details: {
          low_frequency_power: 125000,
          mid_frequency_power: 45000,
          high_frequency_power: 8200,
          visualization_data_url: 'data:image/png;base64,freqMockData',
        },
        observations: ['2D FFT spectrum computed.'],
      },
      {
        name: 'regional',
        status: 'completed',
        metrics: { max_deviation_score: 1.8 },
        details: {
          visualization_data_url: 'data:image/png;base64,regionalMockData',
          regional_anomalies: [
            { row: 0, col: 0, deviation_score: 1.2, variation_level: 'Nominal' },
          ],
        },
        observations: ['16 spatial regions evaluated.'],
      },
      {
        name: 'synthesis',
        status: 'completed',
        metrics: {},
        details: {
          evidence_summary: {
            relationship: 'consistent',
            synthesis_statement: 'Multi-domain analysis complete.',
          },
        },
        observations: ['Synthesis complete.'],
      },
    ],
  };

  const normalized = normalizeBackendAnalysisResponse(raw);

  // Visualizations
  assert.equal(normalized.visualizations.elaDataUrl, 'data:image/png;base64,elaMockData');
  assert.equal(normalized.visualizations.noiseDataUrl, 'data:image/png;base64,noiseMockData');
  assert.equal(normalized.visualizations.frequencyDataUrl, 'data:image/png;base64,freqMockData');
  assert.equal(normalized.visualizations.regionalHeatmapDataUrl, 'data:image/png;base64,regionalMockData');

  // Frequency spectrum points
  assert.equal(normalized.frequencyProfile.length, 3);
  assert.equal(normalized.frequencyProfile[0].band, 'Low Frequency');
  assert.equal(normalized.frequencyProfile[0].magnitude, 125000);

  // Metadata sanitization: GPS coordinates stripped
  assert.equal(normalized.sanitizedMetadata.camera_make, 'Canon');
  assert.equal(normalized.sanitizedMetadata.camera_model, 'EOS R5');
  assert.equal('gps_latitude' in normalized.sanitizedMetadata, false);
  assert.equal('gps_longitude' in normalized.sanitizedMetadata, false);
  assert.equal('altitude' in normalized.sanitizedMetadata, false);
  assert.equal(normalized.gpsStrippedNotice, true);
});
