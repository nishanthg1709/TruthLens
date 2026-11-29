interface ApiUrlPolicy {
  production: boolean;
  development: boolean;
  allowedOrigins: string[];
  defaultUrl: string;
}

function buildEnvironment(): Record<string, string | boolean | undefined> {
  return (import.meta as ImportMeta & {
    env?: Record<string, string | boolean | undefined>;
  }).env ?? {};
}

export function getDefaultApiBaseUrl(): string {
  const envUrl = buildEnvironment().VITE_API_BASE_URL as string | undefined;
  return (envUrl && envUrl.trim().replace(/\/+$/, '')) || 'http://localhost:8000';
}

function getApiUrlPolicy(): ApiUrlPolicy {
  const env = buildEnvironment();
  return {
    production: env.PROD === true,
    development: env.DEV === true || env.PROD !== true,
    allowedOrigins: String(env.VITE_ALLOWED_API_ORIGINS ?? '')
      .split(',')
      .map((origin) => origin.trim())
      .filter(Boolean),
    defaultUrl: getDefaultApiBaseUrl(),
  };
}

export function validateAnalysisApiBaseUrl(
  input: string,
  policy: ApiUrlPolicy = getApiUrlPolicy()
): string {
  let url: URL;
  try {
    url = new URL(input.trim());
  } catch {
    throw new ForensicApiError('Enter a valid forensic backend URL.', 'INVALID_RESPONSE');
  }

  if (
    !['http:', 'https:'].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash
  ) {
    throw new ForensicApiError('The forensic backend URL is not an allowed destination.', 'INVALID_RESPONSE');
  }

  const hostname = url.hostname.toLowerCase();
  const isLocalhost =
    hostname === 'localhost' ||
    hostname === '127.0.0.1' ||
    hostname === '[::1]' ||
    hostname === '::1';

  if (policy.production && url.protocol !== 'https:') {
    throw new ForensicApiError('Production forensic backend URLs must use HTTPS.', 'INVALID_RESPONSE');
  }
  if (url.protocol === 'http:' && !(policy.development && isLocalhost)) {
    throw new ForensicApiError(
      'Insecure HTTP is permitted only for localhost during development.',
      'INVALID_RESPONSE'
    );
  }

  const configuredOrigins = [...policy.allowedOrigins];
  try {
    configuredOrigins.push(new URL(policy.defaultUrl).origin);
  } catch {
    if (policy.production) {
      throw new ForensicApiError(
        'The production forensic backend URL is not configured correctly.',
        'INVALID_RESPONSE'
      );
    }
  }

  const approvedOrigins = new Set<string>();
  for (const origin of configuredOrigins) {
    try {
      const parsed = new URL(origin);
      if (parsed.origin === origin.replace(/\/+$/, '')) approvedOrigins.add(parsed.origin);
    } catch {
      throw new ForensicApiError(
        'The configured forensic backend origin allowlist is invalid.',
        'INVALID_RESPONSE'
      );
    }
  }

  if (url.protocol === 'https:' && !approvedOrigins.has(url.origin)) {
    throw new ForensicApiError(
      'This forensic backend origin is not approved for sending authenticated evidence.',
      'INVALID_RESPONSE'
    );
  }

  return `${url.origin}${url.pathname.replace(/\/+$/, '')}`;
}

export class ForensicApiError extends Error {
  public readonly statusCode: number | null;
  public readonly backendCode: string | null;
  public readonly code:
    | 'NETWORK_ERROR'
    | 'TIMEOUT'
    | 'AUTH_REQUIRED'
    | 'AUTHENTICATION_ERROR'
    | 'FORBIDDEN'
    | 'VALIDATION_ERROR'
    | 'SERVER_ERROR'
    | 'INVALID_RESPONSE';

  constructor(
    message: string,
    code: ForensicApiError['code'],
    statusCode: number | null = null,
    backendCode: string | null = null
  ) {
    super(message);
    this.name = 'ForensicApiError';
    this.code = code;
    this.statusCode = statusCode;
    this.backendCode = backendCode;
  }
}

export async function fetchWithTimeout(
  url: string,
  options: RequestInit = {},
  timeoutMs = 30000
): Promise<Response> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(url, {
      ...options,
      signal: controller.signal,
    });
    return response;
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ForensicApiError(
        `Forensic engine request timed out after ${Math.round(timeoutMs / 1000)}s.`,
        'TIMEOUT'
      );
    }
    throw new ForensicApiError(
      'Unable to connect to the TruthLens forensic backend. Verify the FastAPI service is running and CORS is enabled.',
      'NETWORK_ERROR'
    );
  } finally {
    window.clearTimeout(timer);
  }
}
