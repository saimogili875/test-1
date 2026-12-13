import { fetchCsrfToken, getClerkToken } from '@/lib/api-client';

/**
 * Builds auth and CSRF headers required for Django session/Clerk-authenticated
 * uploads and mutating requests that bypass apiClient (e.g., XMLHttpRequest).
 *
 * NOTE: Never attach these headers to cross-origin presigned R2/S3 PUT requests.
 */
export async function getUploadHeaders(
  forceRefreshCsrf = false
): Promise<Record<string, string>> {
  const [token, csrfToken] = await Promise.all([
    getClerkToken(),
    fetchCsrfToken(forceRefreshCsrf),
  ]);

  const headers: Record<string, string> = {};
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  if (csrfToken) {
    headers['X-CSRFToken'] = csrfToken;
  }
  return headers;
}

/**
 * Returns true if an HTTP response represents a Django/DRF CSRF failure.
 */
export function isCsrfErrorResponse(status: number, body: unknown): boolean {
  if (status !== 403) return false;
  if (typeof body === 'string') {
    return body.toLowerCase().includes('csrf');
  }
  if (body && typeof body === 'object') {
    try {
      return JSON.stringify(body).toLowerCase().includes('csrf');
    } catch {
      return false;
    }
  }
  return false;
}
