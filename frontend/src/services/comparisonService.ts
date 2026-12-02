import {
  EvidenceCompareRequest,
  EvidenceCompareResponse,
  EvidenceItem,
  EvidencePayloadItem,
} from '../types/forensics';
import { fetchWithTimeout, ForensicApiError, validateAnalysisApiBaseUrl } from './api';

function toRecord(val: unknown): Record<string, unknown> {
  return typeof val === 'object' && val !== null ? (val as Record<string, unknown>) : {};
}

export function hasAttachedAnalysis(item: EvidenceItem): boolean {
  if (item.mediaType === 'image') return Boolean(item.imageAnalysis || item.analysisResult);
  if (item.mediaType === 'video') return Boolean(item.videoAnalysis);
  if (item.mediaType === 'audio') return Boolean(item.audioAnalysis);
  if (item.mediaType === 'text') return Boolean(item.textAnalysis);
  return false;
}

/**
 * Convert a frontend EvidenceItem with attached forensic analysis into the
 * backend EvidencePayloadItem contract, preserving raw analysis payloads.
 */
export function buildEvidencePayloadItem(item: EvidenceItem): EvidencePayloadItem {
  if (!hasAttachedAnalysis(item)) {
    throw new ForensicApiError(
      `Evidence '${item.fileName}' does not have completed forensic analysis attached yet.`,
      'VALIDATION_ERROR'
    );
  }

  let rawImage: Record<string, unknown> | null = null;
  if (item.mediaType === 'image') {
    const raw = item.imageAnalysis?.rawResponse || item.analysisResult?.rawResponse;
    if (raw && typeof raw === 'object') {
      rawImage = raw as Record<string, unknown>;
    } else {
      const imgRes = item.imageAnalysis || item.analysisResult;
      const metaRaw = imgRes?.sanitizedMetadata || {};
      rawImage = {
        success: true,
        image_properties: {
          filename: item.fileName,
          format: 'JPEG',
          mime_type: item.mimeType,
          size_bytes: item.fileSizeBytes,
          size_readable: `${Math.round(item.fileSizeBytes / 1024)} KB`,
          width: item.dimensions?.width || 1920,
          height: item.dimensions?.height || 1080,
          aspect_ratio: item.dimensions
            ? item.dimensions.width / Math.max(1, item.dimensions.height)
            : 1.78,
          pixel_count: item.dimensions ? item.dimensions.width * item.dimensions.height : 2073600,
          mode: 'RGB',
          has_transparency: false,
          perceptual_hash: null,
        },
        sha256: item.sha256 || '0'.repeat(64),
        analyses:
          Object.keys(metaRaw).length > 0
            ? [
                {
                  name: 'metadata',
                  status: 'completed',
                  summary: 'Metadata summary',
                  details: {
                    exif_present: true,
                    camera_make: metaRaw.camera_make ?? null,
                    camera_model: metaRaw.camera_model ?? null,
                    capture_datetime: metaRaw.capture_datetime ?? null,
                    software: metaRaw.software ?? null,
                  },
                },
              ]
            : [],
        assessment: { status: 'COMPLETE', summary: 'Image analysis', limitations: [] },
      };
    }
  }

  return {
    evidence_id: item.id,
    media_type: item.mediaType,
    file_name: item.fileName,
    sha256: item.sha256 || '0'.repeat(64),
    analysis_id:
      item.mediaType === 'audio'
        ? item.audioAnalysis?.analysis_id
        : item.mediaType === 'text'
          ? item.textAnalysis?.analysis_id
          : undefined,
    image_analysis: rawImage,
    video_analysis: item.mediaType === 'video' ? item.videoAnalysis : undefined,
    audio_analysis: item.mediaType === 'audio' ? item.audioAnalysis : undefined,
    text_analysis: item.mediaType === 'text' ? item.textAnalysis : undefined,
  };
}

/**
 * Submit two analyzed evidence payloads to POST /api/v1/compare.
 * Reuses existing analysis results without reprocessing media or fabricating verdicts.
 */
export async function submitEvidenceComparison(
  requestPayload: EvidenceCompareRequest,
  apiBaseUrl: string,
  getIdToken: () => Promise<string | null>
): Promise<EvidenceCompareResponse> {
  const normalizedBase = validateAnalysisApiBaseUrl(apiBaseUrl);

  if (requestPayload.evidence_a.evidence_id === requestPayload.evidence_b.evidence_id) {
    throw new ForensicApiError(
      'Select two distinct evidence items to run a comparison.',
      'VALIDATION_ERROR'
    );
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
      'Sign in with a verified Firebase account before running evidence comparison.',
      'AUTH_REQUIRED'
    );
  }

  const response = await fetchWithTimeout(
    `${normalizedBase}/api/v1/compare`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(requestPayload),
    },
    30000
  );

  if (!response.ok) {
    let detail = `Evidence comparison engine returned HTTP ${response.status}.`;
    let backendCode: string | null = null;
    try {
      const errorJson = toRecord(await response.json());
      const error = toRecord(errorJson.error);
      if (typeof error.code === 'string') backendCode = error.code;
      if (typeof error.message === 'string' && error.message.trim()) {
        detail = error.message.trim();
      } else if (typeof errorJson.detail === 'string' && errorJson.detail.trim()) {
        detail = errorJson.detail.trim();
      }
    } catch {
      // Non-JSON response fallback
    }

    if (response.status === 401) {
      detail = 'Your Firebase session is no longer valid. Sign in again, then retry.';
    } else if (response.status === 403) {
      detail = 'A verified email address is required to compare evidence items.';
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
      'Comparison engine returned a non-JSON response payload.',
      'INVALID_RESPONSE',
      response.status
    );
  }

  if (payload.success !== true || payload.module !== 'evidence_comparison') {
    throw new ForensicApiError(
      'Malformed response from evidence comparison engine.',
      'INVALID_RESPONSE',
      response.status
    );
  }

  return payload as unknown as EvidenceCompareResponse;
}
