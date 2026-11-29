import { BACKEND_LIMITS } from '../constants/assets';
import { BackendHealthState } from '../types/forensics';
import { fetchWithTimeout, ForensicApiError, validateAnalysisApiBaseUrl } from './api';

function getLimits(): BackendHealthState['limits'] {
  return {
    maxFileSizeMb: BACKEND_LIMITS.MAX_FILE_SIZE_MB,
    maxDimensionPx: BACKEND_LIMITS.MAX_DIMENSION_PX,
    maxMegapixels: BACKEND_LIMITS.MAX_MEGAPIXELS,
  };
}

async function probeHealth(apiBaseUrl: string, timeoutMs: number) {
  const start = performance.now();
  const response = await fetchWithTimeout(`${apiBaseUrl}/health`, { method: 'GET' }, timeoutMs);
  const elapsedMs = Math.round(performance.now() - start);
  if (!response.ok) {
    throw new ForensicApiError(
      `Backend responded with HTTP ${response.status} (${response.statusText || 'Error'}) on GET /health.`,
      'SERVER_ERROR',
      response.status
    );
  }

  let payload: Record<string, unknown>;
  try {
    payload = (await response.json()) as Record<string, unknown>;
  } catch {
    throw new ForensicApiError('Backend returned a non-JSON health response.', 'INVALID_RESPONSE');
  }
  if (payload.status !== 'healthy') {
    throw new ForensicApiError(
      'Backend health response did not report a healthy status.',
      'INVALID_RESPONSE',
      response.status
    );
  }

  return {
    elapsedMs,
    version:
      typeof payload.version === 'string'
        ? payload.version
        : typeof payload.api_version === 'string'
          ? payload.api_version
          : null,
  };
}

async function probeReadiness(apiBaseUrl: string, timeoutMs: number) {
  const response = await fetchWithTimeout(`${apiBaseUrl}/ready`, { method: 'GET' }, timeoutMs);
  if (!response.ok) {
    return {
      status: 'unavailable' as const,
      confirmed: false,
      errorMessage: `Backend readiness endpoint returned HTTP ${response.status}.`,
    };
  }

  let payload: Record<string, unknown>;
  try {
    payload = (await response.json()) as Record<string, unknown>;
  } catch {
    return {
      status: 'unavailable' as const,
      confirmed: false,
      errorMessage: 'Backend readiness endpoint returned an unreadable response.',
    };
  }

  if (
    payload.status === 'partial' &&
    payload.process_status === 'healthy' &&
    payload.analysis_status === 'available' &&
    payload.authentication_status === 'configured_unverified' &&
    payload.protected_analysis_ready === false
  ) {
    return {
      status: 'partial' as const,
      confirmed: false,
      errorMessage:
        'Analysis code is available, but live Firebase token verification has not been confirmed by the public readiness probe.',
    };
  }

  return {
    status: 'unavailable' as const,
    confirmed: false,
    errorMessage: 'Backend readiness response did not provide a recognized capability status.',
  };
}

export async function checkBackendHealth(
  apiBaseUrl: string,
  previousSuccessAt: string | null = null,
  timeoutMs = 5000
): Promise<BackendHealthState> {
  let normalizedBase: string;
  try {
    normalizedBase = validateAnalysisApiBaseUrl(apiBaseUrl);
  } catch (error) {
    const message = error instanceof Error ? error.message : 'Backend URL is not approved.';
    const timestamp = new Date().toISOString();
    return {
      status: 'disconnected',
      analysisEndpointStatus: 'unavailable',
      apiBaseUrl,
      lastCheckedAt: timestamp,
      lastSuccessAt: previousSuccessAt,
      responseTimeMs: null,
      version: null,
      supportedFormats: [...BACKEND_LIMITS.SUPPORTED_IMAGE_LABELS],
      limits: getLimits(),
      errorMessage: message,
      analysisEndpointError: message,
      endpointsConfirmed: { health: false, analyze: false },
    };
  }
  const nowIso = new Date().toISOString();
  const [healthResult, readinessResult] = await Promise.allSettled([
    probeHealth(normalizedBase, timeoutMs),
    probeReadiness(normalizedBase, timeoutMs),
  ]);
  const health = healthResult.status === 'fulfilled' ? healthResult.value : null;
  const healthError =
    healthResult.status === 'rejected'
      ? healthResult.reason instanceof ForensicApiError
        ? healthResult.reason.message
        : 'Unable to reach backend health endpoint.'
      : null;
  let analysisEndpointStatus: BackendHealthState['analysisEndpointStatus'] = 'unknown';
  let analysisEndpointError: string | null = null;
  let analysisConfirmed = false;

  if (readinessResult.status === 'fulfilled') {
    analysisEndpointStatus = readinessResult.value.status;
    analysisEndpointError = readinessResult.value.errorMessage;
    analysisConfirmed = readinessResult.value.confirmed;
  } else if (readinessResult.reason instanceof ForensicApiError) {
    analysisEndpointStatus = 'unreachable';
    analysisEndpointError = readinessResult.reason.message;
  } else {
    analysisEndpointStatus = 'unreachable';
    analysisEndpointError = 'Unable to reach GET /ready.';
  }

  return {
    status: health ? 'connected' : 'disconnected',
    analysisEndpointStatus,
    apiBaseUrl: normalizedBase,
    lastCheckedAt: nowIso,
    lastSuccessAt: health ? nowIso : previousSuccessAt,
    responseTimeMs: health?.elapsedMs ?? null,
    version: health?.version ?? null,
    supportedFormats: [...BACKEND_LIMITS.SUPPORTED_IMAGE_LABELS],
    limits: getLimits(),
    errorMessage: healthError,
    analysisEndpointError,
    endpointsConfirmed: {
      health: health !== null,
      analyze: analysisConfirmed,
    },
  };
}
