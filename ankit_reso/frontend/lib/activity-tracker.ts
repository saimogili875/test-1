import { buildApiUrl } from './api-client';

export type ActivityEventType =
  | 'PAGE_VIEW'
  | 'BOOK_VIEW'
  | 'COURSE_VIEW'
  | 'CLICK'
  | 'VIDEO_PLAY'
  | 'TEST_START'
  | 'PURCHASE';

export interface ActivityEventPayload {
  event_type: ActivityEventType;
  path: string;
  entity_type?: string;
  entity_id?: string;
  metadata?: Record<string, string | number | boolean | null>;
  session_id?: string;
  visitor_id?: string;
}

const BOT_RE = /bot|crawler|spider|headless|lighthouse/i;
const SESSION_KEY = 'adept_activity_sid';
const VISITOR_COOKIE = 'adept_vid';

let queue: ActivityEventPayload[] = [];
let flushTimer: ReturnType<typeof setTimeout> | null = null;
let trackingEnabled = false;
let guestMode = false;
let retryCount = 0;

export function getOrCreateVisitorId(): string {
  if (typeof document === 'undefined') return '';
  try {
    const match = document.cookie.match(new RegExp(`(?:^|; )${VISITOR_COOKIE}=([^;]+)`));
    if (match && match[1]) return decodeURIComponent(match[1]);
    const vid =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `v-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    document.cookie = `${VISITOR_COOKIE}=${encodeURIComponent(vid)}; Max-Age=31536000; Path=/; SameSite=Lax`;
    return vid;
  } catch {
    return '';
  }
}

function getSessionId(): string {
  if (typeof window === 'undefined') return '';
  try {
    let sid = window.sessionStorage.getItem(SESSION_KEY);
    if (!sid) {
      sid = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      window.sessionStorage.setItem(SESSION_KEY, sid);
    }
    return sid;
  } catch {
    return '';
  }
}

export function sanitizeActivityPath(rawPath: string): string {
  const pathOnly = (rawPath || '/').split('?')[0].split('#')[0];
  return pathOnly
    .replace(/[^/\s@]+@[^/\s@]+\.[^/\s@]+/g, '[redacted]')
    .replace(/(?:\+91|91)?[6-9]\d{9}/g, '[redacted]')
    .slice(0, 500);
}

export function setActivityTrackingEnabled(enabled: boolean, isGuest = false): void {
  trackingEnabled = enabled;
  guestMode = isGuest;
  if (!enabled) {
    queue = [];
    if (flushTimer) {
      clearTimeout(flushTimer);
      flushTimer = null;
    }
  }
}

export function flushActivityQueue(useBeacon = false): void {
  if (flushTimer) {
    clearTimeout(flushTimer);
    flushTimer = null;
  }
  if (!trackingEnabled || queue.length === 0 || typeof window === 'undefined') {
    return;
  }
  if (BOT_RE.test(navigator.userAgent || '')) {
    queue = [];
    return;
  }

  const batch = queue.splice(0, 25);
  const visitorId = getOrCreateVisitorId();
  const body = JSON.stringify(
    guestMode ? { visitor_id: visitorId, events: batch } : { events: batch }
  );
  const endpoint = buildApiUrl(
    guestMode ? '/api/auth/activity/guest-batch/' : '/api/auth/activity/batch/'
  );

  if (useBeacon && typeof navigator.sendBeacon === 'function') {
    const blob = new Blob([body], { type: 'application/json' });
    const sent = navigator.sendBeacon(endpoint, blob);
    if (sent) {
      retryCount = 0;
      return;
    }
  }

  fetch(endpoint, {
    method: 'POST',
    credentials: 'include',
    keepalive: useBeacon,
    headers: {
      'Content-Type': 'application/json',
    },
    body,
  })
    .then((res) => {
      if (res.ok) {
        retryCount = 0;
      } else if (res.status >= 500 && retryCount < 2) {
        retryCount += 1;
        queue = [...batch, ...queue].slice(0, 50);
        scheduleFlush(3000 * retryCount);
      }
    })
    .catch(() => {
      if (retryCount < 2) {
        retryCount += 1;
        queue = [...batch, ...queue].slice(0, 50);
        scheduleFlush(3000 * retryCount);
      }
    });
}

function scheduleFlush(delayMs = 1500): void {
  if (flushTimer) return;
  flushTimer = setTimeout(() => {
    flushTimer = null;
    flushActivityQueue(false);
  }, delayMs);
}

export function trackActivityEvent(event: ActivityEventPayload): void {
  if (!trackingEnabled || typeof window === 'undefined') return;
  if (BOT_RE.test(navigator.userAgent || '')) return;

  queue.push({
    ...event,
    path: sanitizeActivityPath(event.path),
    session_id: event.session_id || getSessionId(),
    visitor_id: event.visitor_id || getOrCreateVisitorId(),
  });

  if (queue.length >= 10) {
    flushActivityQueue(false);
  } else {
    scheduleFlush(1500);
  }
}
