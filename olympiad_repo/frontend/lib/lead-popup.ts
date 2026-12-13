export const LEAD_SUBMITTED_COOKIE = 'adept_lead_submitted';
export const LEAD_SNOOZE_COOKIE = 'adept_lead_snooze_until';

const EXCLUDED_PREFIXES = [
  '/admin',
  '/sign-in',
  '/sign-up',
  '/login',
  '/register',
  '/signup',
  '/forgot-password',
  '/reset-password',
  '/checkout',
  '/payment',
  '/payments',
  '/order',
  '/books/order',
];

export function isExcludedLeadPath(pathname: string | null | undefined): boolean {
  if (!pathname) return false;
  const clean = pathname.split('?')[0].split('#')[0].toLowerCase();
  return EXCLUDED_PREFIXES.some(
    (prefix) => clean === prefix || clean.startsWith(`${prefix}/`),
  );
}

export interface LeadPopupEligibilityInput {
  isAuthenticated: boolean;
  isAuthLoading: boolean;
  isEnabled: boolean;
  pathname: string | null | undefined;
  nowMs: number;
  snoozedUntilMs: number | null;
  submittedFlag: boolean;
}

export function shouldShowLeadPopup(input: LeadPopupEligibilityInput): boolean {
  if (input.isAuthLoading || input.isAuthenticated) return false;
  if (!input.isEnabled) return false;
  if (input.submittedFlag) return false;
  if (isExcludedLeadPath(input.pathname)) return false;
  if (input.snoozedUntilMs !== null && input.nowMs < input.snoozedUntilMs) {
    return false;
  }
  return true;
}

export function normalizeIndianPhoneClient(raw: string): string {
  const digits = (raw || '').replace(/\D/g, '');
  if (digits.length === 12 && digits.startsWith('91')) return digits.slice(2);
  if (digits.length === 11 && digits.startsWith('0')) return digits.slice(1);
  if (/^[6-9]\d{9}$/.test(digits)) return digits;
  return '';
}

export function isValidEmailClient(raw: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test((raw || '').trim());
}
