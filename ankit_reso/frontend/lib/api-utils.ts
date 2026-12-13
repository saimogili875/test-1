import { apiClient } from './api-client';

/**
 * Utility functions for API response handling.
 */

/**
 * Safely extracts an array from either an unpaginated array response or
 * a DRF PageNumberPagination response ({ count, next, previous, results: [...] }).
 */
export function asList<T>(r: unknown): T[] {
  if (Array.isArray(r)) {
    return r as T[];
  }
  if (
    r &&
    typeof r === 'object' &&
    'results' in r &&
    Array.isArray((r as { results: unknown }).results)
  ) {
    return (r as { results: T[] }).results;
  }
  return [];
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

/**
 * Fetches all pages of a paginated API endpoint until 'next' is null,
 * or returns the array directly if unpaginated.
 */
export async function fetchAllPages<T>(initialEndpoint: string): Promise<T[]> {
  let url: string | null = initialEndpoint;
  const allItems: T[] = [];
  const visitedUrls = new Set<string>();

  while (url && !visitedUrls.has(url)) {
    visitedUrls.add(url);
    const res: unknown = await apiClient.get<unknown>(url);

    if (Array.isArray(res)) {
      allItems.push(...(res as T[]));
      break;
    }

    if (res && typeof res === 'object' && 'results' in res && Array.isArray((res as { results: unknown }).results)) {
      const pageData = res as PaginatedResponse<T>;
      allItems.push(...pageData.results);
      if (pageData.next) {
        // Strip full origin if present so apiClient can handle it properly
        url = pageData.next.replace(/^https?:\/\/[^/]+/, '');
      } else {
        url = null;
      }
    } else {
      break;
    }
  }

  return allItems;
}
