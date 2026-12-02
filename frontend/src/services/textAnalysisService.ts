import { TextForensicResult } from '../types/forensics';
import { fetchWithTimeout, ForensicApiError, validateAnalysisApiBaseUrl } from './api';

export const TEXT_LIMITS = {
  MAX_FILE_BYTES: 2 * 1024 * 1024, // 2 MB
  MAX_FILE_MB: 2,
  MAX_CHARACTERS: 100_000,
} as const;

function toRecord(val: unknown): Record<string, unknown> {
  return typeof val === 'object' && val !== null ? (val as Record<string, unknown>) : {};
}

export interface TextAnalysisSubmitInput {
  file?: File | null;
  text?: string | null;
  clientSha256?: string | null;
  sourceLabel?: string | null;
  claimedTimestamp?: string | null;
  claimedContext?: string | null;
}

/**
 * Validate a selected TXT file before upload without reading unsafe binary types.
 */
export function validateTextFileClient(file: File): string | null {
  const lowerName = file.name.toLowerCase();
  if (!lowerName.endsWith('.txt')) {
    return `Unsupported file '${file.name}'. Only UTF-8 .txt plain-text files are supported.`;
  }
  if (file.type && file.type.toLowerCase() !== 'text/plain') {
    return `Unsupported MIME type '${file.type}'. Only UTF-8 text/plain .txt files are accepted.`;
  }
  if (file.size === 0) {
    return 'Selected .txt file is empty (0 bytes).';
  }
  if (file.size > TEXT_LIMITS.MAX_FILE_BYTES) {
    return `Selected file exceeds the ${TEXT_LIMITS.MAX_FILE_MB} MB limit.`;
  }
  return null;
}

/**
 * Submit pasted text or a UTF-8 .txt file to POST /api/v1/analyze/text.
 * Never executes HTML/scripts and never fabricates results on failure.
 */
export async function submitTextForForensicAnalysis(
  input: TextAnalysisSubmitInput,
  apiBaseUrl: string,
  getIdToken: () => Promise<string | null>
): Promise<TextForensicResult> {
  const normalizedBase = validateAnalysisApiBaseUrl(apiBaseUrl);

  const hasFile = Boolean(input.file);
  const hasText = typeof input.text === 'string';
  if (!hasFile && !hasText) {
    throw new ForensicApiError(
      'Provide pasted text or select a UTF-8 .txt file to analyze.',
      'VALIDATION_ERROR'
    );
  }
  if (hasFile && hasText) {
    throw new ForensicApiError(
      'Submit either a .txt file or pasted text in a single request.',
      'VALIDATION_ERROR'
    );
  }

  if (input.file) {
    const fileErr = validateTextFileClient(input.file);
    if (fileErr) {
      throw new ForensicApiError(fileErr, 'VALIDATION_ERROR');
    }
  } else if (typeof input.text === 'string') {
    if (!input.text.trim()) {
      throw new ForensicApiError(
        'Pasted text cannot be empty or whitespace-only.',
        'VALIDATION_ERROR'
      );
    }
    if (input.text.length > TEXT_LIMITS.MAX_CHARACTERS) {
      throw new ForensicApiError(
        `Text exceeds the maximum length of ${TEXT_LIMITS.MAX_CHARACTERS.toLocaleString()} characters.`,
        'VALIDATION_ERROR'
      );
    }
  }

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
      'Sign in with a verified Firebase account before analyzing text evidence.',
      'AUTH_REQUIRED'
    );
  }

  const formData = new FormData();
  if (input.file) {
    formData.append('file', input.file, input.file.name);
  } else if (typeof input.text === 'string') {
    formData.append('text', input.text);
  }

  if (input.clientSha256) formData.append('client_sha256', input.clientSha256);
  if (input.sourceLabel?.trim()) formData.append('source_label', input.sourceLabel.trim());
  if (input.claimedTimestamp?.trim()) formData.append('claimed_timestamp', input.claimedTimestamp.trim());
  if (input.claimedContext?.trim()) formData.append('claimed_context', input.claimedContext.trim());

  const response = await fetchWithTimeout(
    `${normalizedBase}/api/v1/analyze/text`,
    {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
      body: formData,
    },
    30000
  );

  if (!response.ok) {
    let detail = `Text forensic engine returned HTTP ${response.status}.`;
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
      detail = 'A verified email address is required to analyze text notes.';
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
      'Text forensic engine returned a non-JSON response payload.',
      'INVALID_RESPONSE',
      response.status
    );
  }

  if (payload.success !== true || payload.module !== 'text_forensics') {
    throw new ForensicApiError(
      'Malformed response from text forensic analysis engine.',
      'INVALID_RESPONSE',
      response.status
    );
  }

  return payload as unknown as TextForensicResult;
}
