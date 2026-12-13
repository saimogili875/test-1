export interface VideoErrorDetails {
  kind: 'native' | 'hls';
  code: number | string;
  httpStatus: number | null;
  urlHost: string | null;
  urlExt: string | null;
}

export interface ClassifiedVideoError {
  message: string;
  details: VideoErrorDetails;
}

export function extractSafeUrlParts(rawUrl?: string | null): { urlHost: string | null; urlExt: string | null } {
  if (!rawUrl) return { urlHost: null, urlExt: null };
  try {
    const parsed = new URL(rawUrl, 'https://placeholder.local');
    const urlHost = rawUrl.startsWith('http') ? parsed.hostname || null : null;
    const cleanPath = parsed.pathname || '';
    const lastDot = cleanPath.lastIndexOf('.');
    const lastSlash = cleanPath.lastIndexOf('/');
    const urlExt =
      lastDot > lastSlash && lastDot !== -1 ? cleanPath.slice(lastDot).toLowerCase() : null;
    return { urlHost, urlExt };
  } catch {
    return { urlHost: null, urlExt: null };
  }
}

export function classifyNativeVideoError(
  mediaErrorCode: number | null | undefined,
  rawUrl?: string | null,
  httpStatus: number | null = null
): ClassifiedVideoError {
  const { urlHost, urlExt } = extractSafeUrlParts(rawUrl);
  const code = mediaErrorCode ?? 'UNKNOWN';
  const details: VideoErrorDetails = {
    kind: 'native',
    code,
    httpStatus,
    urlHost,
    urlExt,
  };

  if (httpStatus === 403) {
    return {
      message: 'Access to this video was denied (403). Please sign in again; if it keeps happening, contact support.',
      details,
    };
  }
  if (httpStatus === 404) {
    return {
      message: 'The video file was not found (404). Please contact support.',
      details,
    };
  }
  if (mediaErrorCode === 4 || mediaErrorCode === 3) {
    return {
      message: "This video's format is not supported by your browser. It may still be processing; please try again later or contact support.",
      details,
    };
  }
  return {
    message: 'Could not reach the video server. Check your connection and retry.',
    details,
  };
}

export function classifyHlsError(
  errorType: string,
  errorDetails: string,
  httpStatus: number | null | undefined,
  rawUrl?: string | null
): ClassifiedVideoError {
  const { urlHost, urlExt } = extractSafeUrlParts(rawUrl);
  const status = typeof httpStatus === 'number' ? httpStatus : null;
  const details: VideoErrorDetails = {
    kind: 'hls',
    code: errorDetails || errorType || 'HLS_ERROR',
    httpStatus: status,
    urlHost,
    urlExt,
  };

  if (status === 403) {
    return {
      message: 'Access to this video was denied (403). Please sign in again; if it keeps happening, contact support.',
      details,
    };
  }
  if (status === 404) {
    return {
      message: 'The video file was not found (404). Please contact support.',
      details,
    };
  }
  if (errorType === 'mediaError') {
    return {
      message: "This video's format is not supported by your browser. It may still be processing; please try again later or contact support.",
      details,
    };
  }
  return {
    message: 'Could not reach the video server. Check your connection and retry.',
    details,
  };
}

export const HLS_RETRY_BACKOFF_MS = [1000, 2000, 4000] as const;

export function createBoundedRetryScheduler(
  maxRetries = HLS_RETRY_BACKOFF_MS.length,
  backoffs: readonly number[] = HLS_RETRY_BACKOFF_MS
) {
  let attempts = 0;
  return {
    get attempts() {
      return attempts;
    },
    nextDelayMs(): number | null {
      if (attempts >= maxRetries) return null;
      const delay = backoffs[attempts] ?? backoffs[backoffs.length - 1] ?? 1000;
      attempts += 1;
      return delay;
    },
    reset() {
      attempts = 0;
    },
  };
}
