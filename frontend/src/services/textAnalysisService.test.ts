import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { ForensicApiError } from './api';
import {
  submitTextForForensicAnalysis,
  TEXT_LIMITS,
  validateTextFileClient,
} from './textAnalysisService';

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

function makeTextResponse(overrides?: Record<string, unknown>) {
  return {
    success: true,
    application: 'TruthLens',
    module: 'text_forensics',
    analysis_id: 'txt_123456789abc',
    provenance: {
      input_mode: 'pasted_text',
      encoding_detected: 'utf-8',
      bom_present: false,
      original_byte_length: 42,
      original_bytes_sha256: 'a'.repeat(64),
      normalized_representation_form: 'NFC',
      normalized_byte_length: 42,
      normalized_representation_sha256: 'a'.repeat(64),
      client_sha256: 'a'.repeat(64),
      matches_client_hash: true,
      hash_integrity_status: 'VERIFIED',
      integrity_statement: 'Matched.',
      user_supplied_metadata: {
        source_label: 'Field Note',
        claimed_timestamp: '2026-11-18T17:48:00Z',
        claimed_context: null,
        original_filename: null,
        authenticated: false,
        trust_status: 'UNVERIFIED_USER_CLAIM',
        statement: 'User claim only.',
      },
      server_processing_metadata: {
        processed_at_utc: '2026-11-18T18:00:00Z',
        server_engine: 'TruthLens Text & Context Notes Forensics',
        processing_duration_ms: 4.2,
        statement: 'Server time.',
      },
    },
    statistics: {
      character_count: 42,
      character_count_no_whitespace: 35,
      normalized_character_count: 42,
      word_count: 7,
      unique_word_count: 7,
      sentence_count: 1,
      paragraph_count: 1,
      line_count: 1,
      average_word_length: 5.0,
      average_words_per_sentence: 7.0,
      lexical_diversity_ttr: 1.0,
    },
    unicode_analysis: {
      is_nfc_normalized: true,
      is_nfkc_normalized: true,
      nfc_delta_chars: 0,
      nfkc_delta_chars: 0,
      invisible_char_count: 0,
      bidi_control_count: 0,
      mixed_script_token_count: 0,
      total_suspicious_findings: 0,
      findings: [],
      findings_truncated: false,
      script_distribution: [{ script: 'Latin', character_count: 35, percentage: 100.0 }],
      method: 'Deterministic scan.',
      limitations: ['Script != language.'],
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
      method: 'Line scan.',
      limitations: ['Line endings vary.'],
    },
    structural_analysis: {
      repeated_phrases: [],
      duplicate_line_count: 0,
      duplicate_lines_sample: [],
      formatting_irregularities: [],
      markup_or_code_patterns_detected: [],
      quote_style: 'NONE',
      dash_style: 'NONE',
      line_length_mean: 42.0,
      line_length_std: 0.0,
      method: 'N-gram scan.',
      limitations: ['Not deception detection.'],
    },
    timestamp_extraction: {
      total_matches: 0,
      matches: [],
      matches_truncated: false,
      method: 'Regex scan.',
      limitations: ['Unverified claims.'],
    },
    url_domain_extraction: {
      total_matches: 0,
      unique_domains: [],
      matches: [],
      matches_truncated: false,
      network_requests_performed: false,
      method: 'Passive urlsplit.',
      limitations: ['No lookups.'],
    },
    language_identification: {
      status: 'UNAVAILABLE',
      detected_language: null,
      confidence: null,
      method: 'Not performed',
      reason: 'No dependency installed.',
      limitations: [],
    },
    methodology: [],
    assessment: {
      status: 'COMPLETE',
      summary: 'Completed.',
      key_observations: [],
      review_triggers: [],
      limitations: [],
    },
    disclosures: ['Inert plain text only.'],
    ...overrides,
  };
}

test('validateTextFileClient rejects non-txt, empty, and oversized files', () => {
  const htmlFile = new File(['<h1>hi</h1>'], 'page.html', { type: 'text/html' });
  assert.match(validateTextFileClient(htmlFile) || '', /Only UTF-8 \.txt/i);

  const emptyTxt = new File([], 'empty.txt', { type: 'text/plain' });
  assert.match(validateTextFileClient(emptyTxt) || '', /empty/i);

  const oversized = new File([new Uint8Array(TEXT_LIMITS.MAX_FILE_BYTES + 1)], 'big.txt', {
    type: 'text/plain',
  });
  assert.match(validateTextFileClient(oversized) || '', /2 MB limit/i);

  const validTxt = new File(['hello'], 'valid.txt', { type: 'text/plain' });
  assert.strictEqual(validateTextFileClient(validTxt), null);
});

test('requires Firebase token before submitting text analysis', async () => {
  await assert.rejects(
    () =>
      submitTextForForensicAnalysis(
        { text: 'Witness note' },
        'http://127.0.0.1:8000',
        async () => null
      ),
    (err: unknown) => err instanceof ForensicApiError && err.code === 'AUTH_REQUIRED'
  );
});

test('submits pasted text with client sha256 and parses structured result', async () => {
  installWindowTimers();
  let capturedAuth = '';
  let capturedClientHash: FormDataEntryValue | null = null;
  let capturedSourceLabel: FormDataEntryValue | null = null;

  globalThis.fetch = (async (_url: string | URL | Request, init?: RequestInit) => {
    capturedAuth = (init?.headers as Record<string, string>)?.Authorization || '';
    const body = init?.body as FormData | undefined;
    capturedClientHash = body?.get('client_sha256') ?? null;
    capturedSourceLabel = body?.get('source_label') ?? null;
    return new Response(JSON.stringify(makeTextResponse()), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;

  const res = await submitTextForForensicAnalysis(
    {
      text: 'Transit log entry 2026-11-18T17:48:00Z',
      clientSha256: 'a'.repeat(64),
      sourceLabel: 'Field Note',
      claimedTimestamp: '2026-11-18T17:48:00Z',
    },
    'http://127.0.0.1:8000',
    async () => 'firebase-token'
  );

  assert.strictEqual(capturedAuth, 'Bearer firebase-token');
  assert.strictEqual(capturedClientHash, 'a'.repeat(64));
  assert.strictEqual(capturedSourceLabel, 'Field Note');
  assert.strictEqual(res.module, 'text_forensics');
  assert.strictEqual(res.provenance.hash_integrity_status, 'VERIFIED');
});

test('rejects 401 and malformed text_forensics responses', async () => {
  installWindowTimers();

  globalThis.fetch = (async () =>
    new Response(
      JSON.stringify({ success: false, error: { code: 'http_error', message: 'Invalid token' } }),
      { status: 401, headers: { 'Content-Type': 'application/json' } }
    )) as typeof fetch;

  await assert.rejects(
    () =>
      submitTextForForensicAnalysis(
        { text: 'Test note' },
        'http://127.0.0.1:8000',
        async () => 'bad-token'
      ),
    (err: unknown) => err instanceof ForensicApiError && err.code === 'AUTHENTICATION_ERROR'
  );

  globalThis.fetch = (async () =>
    new Response(JSON.stringify({ success: true, module: 'wrong_module' }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })) as typeof fetch;

  await assert.rejects(
    () =>
      submitTextForForensicAnalysis(
        { text: 'Test note' },
        'http://127.0.0.1:8000',
        async () => 'good-token'
      ),
    (err: unknown) => err instanceof ForensicApiError && err.code === 'INVALID_RESPONSE'
  );
});
