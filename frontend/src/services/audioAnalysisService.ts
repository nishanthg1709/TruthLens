import { AudioForensicResult } from '../types/forensics';
import { fetchWithTimeout, ForensicApiError, validateAnalysisApiBaseUrl } from './api';

function toRecord(val: unknown): Record<string, unknown> {
  return typeof val === 'object' && val !== null ? (val as Record<string, unknown>) : {};
}

export interface AudioAnalysisOptions {
  clientSha256?: string;
}

/**
 * Submits an audio file to the FastAPI backend at POST /api/v1/analyze/audio.
 * Sends original audio and optional client-side pre-calculated SHA-256 for bilateral
 * verification.
 * Never fabricates results on failure.
 */
export async function submitAudioForForensicAnalysis(
  file: File,
  apiBaseUrl: string,
  getIdToken: () => Promise<string | null>,
  options?: AudioAnalysisOptions
): Promise<AudioForensicResult> {
  const normalizedBase = validateAnalysisApiBaseUrl(apiBaseUrl);

  let token: string | null;
  try {
    token = await getIdToken();
  } catch {
    throw new ForensicApiError(
      'Unable to retrieve your Firebase sign-in token. Please sign in again and retry.',
      'AUTHENTICATION_ERROR'
    );
  }

  if (!token) {
    throw new ForensicApiError(
      'Sign in with a verified Firebase account before submitting audio evidence.',
      'AUTH_REQUIRED'
    );
  }

  const formData = new FormData();
  formData.append('file', file, file.name);

  if (options?.clientSha256) {
    formData.append('client_sha256', options.clientSha256);
  }

  const response = await fetchWithTimeout(
    `${normalizedBase}/api/v1/analyze/audio`,
    {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
      body: formData,
    },
    60000 // 60 second timeout for audio processing
  );

  if (!response.ok) {
    let detail = `Audio forensic engine returned HTTP ${response.status}.`;
    let backendCode: string | null = null;
    try {
      const errorJson = toRecord(await response.json());
      const error = toRecord(errorJson.error);
      if (typeof error.code === 'string') backendCode = error.code;
      if (typeof error.message === 'string' && error.message.trim()) {
        detail = error.message.trim();
      }
    } catch {
      // Non-JSON response fallback
    }

    if (response.status === 401) {
      detail = 'Your Firebase session is no longer valid. Sign in again, then retry the analysis.';
    } else if (response.status === 403) {
      detail = 'A verified email address is required to analyze audio files.';
    }

    throw new ForensicApiError(
      detail,
      response.status === 401
        ? 'AUTHENTICATION_ERROR'
        : response.status === 403
          ? 'FORBIDDEN'
          : response.status >= 400 && response.status < 500
            ? 'VALIDATION_ERROR'
            : 'SERVER_ERROR',
      response.status,
      backendCode
    );
  }

  let payload: Record<string, unknown>;
  try {
    payload = toRecord(await response.json());
  } catch {
    throw new ForensicApiError(
      'Audio engine returned a non-JSON response payload.',
      'INVALID_RESPONSE',
      response.status
    );
  }

  if (payload.success !== true || payload.module !== 'audio_forensics') {
    throw new ForensicApiError(
      'Malformed response from audio analysis engine.',
      'INVALID_RESPONSE',
      response.status
    );
  }

  return payload as unknown as AudioForensicResult;
}
