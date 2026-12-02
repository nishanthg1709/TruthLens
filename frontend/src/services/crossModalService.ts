import { CrossModalCorrelateRequest, CrossModalCorrelateResponse } from '../types/forensics';
import { fetchWithTimeout, ForensicApiError, validateAnalysisApiBaseUrl } from './api';

function toRecord(val: unknown): Record<string, unknown> {
  return typeof val === 'object' && val !== null ? (val as Record<string, unknown>) : {};
}

/**
 * Submits multi-modal evidence payloads to the FastAPI backend at POST /api/v1/cross-modal/correlate.
 * Reuses existing analysis payloads without re-uploading raw files.
 */
export async function submitCrossModalCorrelation(
  request: CrossModalCorrelateRequest,
  apiBaseUrl: string,
  getIdToken: () => Promise<string | null>
): Promise<CrossModalCorrelateResponse> {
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
      'Sign in with a verified Firebase account before running cross-modal correlation.',
      'AUTH_REQUIRED'
    );
  }

  const response = await fetchWithTimeout(
    `${normalizedBase}/api/v1/cross-modal/correlate`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(request),
    },
    30000 // 30-second timeout for lightweight in-memory payload correlation
  );

  if (!response.ok) {
    let detail = `Cross-modal forensic engine returned HTTP ${response.status}.`;
    let backendCode: string | null = null;
    try {
      const errorJson = toRecord(await response.json());
      const error = toRecord(errorJson.error);
      if (typeof error.code === 'string') backendCode = error.code;
      if (typeof error.message === 'string' && error.message.trim()) {
        detail = error.message.trim();
      } else if (typeof errorJson.detail === 'string') {
        detail = errorJson.detail;
      }
    } catch {
      // Non-JSON response fallback
    }

    if (response.status === 401) {
      detail = 'Your Firebase session is no longer valid. Sign in again, then retry correlation.';
    } else if (response.status === 403) {
      detail = 'A verified email address is required to perform cross-modal correlation.';
    } else if (response.status === 429) {
      detail = 'Analysis request rate limit exceeded. Please wait shortly before retrying.';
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
      'Cross-modal engine returned a non-JSON response payload.',
      'INVALID_RESPONSE',
      response.status
    );
  }

  if (payload.success !== true || payload.module !== 'cross_modal_forensics') {
    throw new ForensicApiError(
      'Malformed response from cross-modal correlation engine.',
      'INVALID_RESPONSE',
      response.status
    );
  }

  return payload as unknown as CrossModalCorrelateResponse;
}
