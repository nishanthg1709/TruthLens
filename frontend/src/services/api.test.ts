import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ForensicApiError, validateAnalysisApiBaseUrl } from './api';

const productionPolicy = {
  production: true,
  development: false,
  allowedOrigins: ['https://api.truthlens.example'],
  defaultUrl: 'https://api.truthlens.example',
};

test('allows an approved HTTPS deployment origin', () => {
  assert.equal(
    validateAnalysisApiBaseUrl('https://api.truthlens.example/v1/', productionPolicy),
    'https://api.truthlens.example/v1'
  );
});

test('rejects unapproved origins and insecure production HTTP', () => {
  assert.throws(
    () => validateAnalysisApiBaseUrl('https://other.example', productionPolicy),
    (error: unknown) => error instanceof ForensicApiError
  );
  assert.throws(
    () => validateAnalysisApiBaseUrl('http://api.truthlens.example', productionPolicy),
    (error: unknown) => error instanceof ForensicApiError
  );
});

test('permits HTTP only for localhost in development', () => {
  assert.equal(
    validateAnalysisApiBaseUrl('http://localhost:8000/', {
      production: false,
      development: true,
      allowedOrigins: [],
      defaultUrl: 'http://localhost:8000',
    }),
    'http://localhost:8000'
  );
  assert.throws(
    () =>
      validateAnalysisApiBaseUrl('http://api.truthlens.example', {
        production: false,
        development: true,
        allowedOrigins: [],
        defaultUrl: 'http://localhost:8000',
      }),
    (error: unknown) => error instanceof ForensicApiError
  );
});

test('rejects malformed or credential-bearing URLs', () => {
  for (const url of ['not-a-url', 'https://user:password@api.truthlens.example']) {
    assert.throws(
      () => validateAnalysisApiBaseUrl(url, productionPolicy),
      (error: unknown) => error instanceof ForensicApiError
    );
  }
});
