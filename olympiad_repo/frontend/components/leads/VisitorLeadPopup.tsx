'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { CheckCircle2, Loader2, X } from 'lucide-react';
import { buildApiUrl } from '@/lib/api-client';
import { useAuth } from '@/hooks/use-auth';
import { getOrCreateVisitorId } from '@/lib/activity-tracker';
import {
  isValidEmailClient,
  LEAD_SNOOZE_COOKIE,
  LEAD_SUBMITTED_COOKIE,
  normalizeIndianPhoneClient,
  shouldShowLeadPopup,
} from '@/lib/lead-popup';

interface LeadClassOption {
  id: string;
  name: string;
  slug: string;
  order: number;
}

interface LeadConfigResponse {
  is_enabled: boolean;
  delay_seconds: number;
  reask_days: number;
  interest_options: string[];
  classes: LeadClassOption[];
}

function readCookie(name: string): string {
  if (typeof document === 'undefined') return '';
  const m = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]+)`));
  return m && m[1] ? decodeURIComponent(m[1]) : '';
}

function writeCookie(name: string, value: string, maxAgeSeconds: number) {
  if (typeof document === 'undefined') return;
  document.cookie = `${name}=${encodeURIComponent(value)}; Max-Age=${maxAgeSeconds}; Path=/; SameSite=Lax`;
}

export const VisitorLeadPopup: React.FC = () => {
  const pathname = usePathname();
  const { isAuthenticated, isLoading: isAuthLoading } = useAuth();

  const [config, setConfig] = useState<LeadConfigResponse | null>(null);
  const [open, setOpen] = useState(false);
  const [showMoreMobile, setShowMoreMobile] = useState(false);

  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [classId, setClassId] = useState('');
  const [city, setCity] = useState('');
  const [interest, setInterest] = useState('');
  const [consent, setConsent] = useState(false);
  const [websiteHp, setWebsiteHp] = useState('');

  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submittedSuccess, setSubmittedSuccess] = useState(false);

  // Mobile keyboard-safe viewport height
  const [viewportMaxHeight, setViewportMaxHeight] = useState<string>('92dvh');
  const swipeStartY = useRef<number | null>(null);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const firstInputRef = useRef<HTMLInputElement | null>(null);

  const isSubmittedPersisted = useCallback((visitorId: string): boolean => {
    if (readCookie(LEAD_SUBMITTED_COOKIE) === '1') return true;
    try {
      if (window.localStorage.getItem(LEAD_SUBMITTED_COOKIE) === '1') return true;
      if (visitorId && window.localStorage.getItem(`${LEAD_SUBMITTED_COOKIE}:${visitorId}`) === '1') {
        return true;
      }
    } catch {
      // ignore storage errors
    }
    return false;
  }, []);

  const readSnoozeUntil = useCallback((): number | null => {
    const rawCookie = readCookie(LEAD_SNOOZE_COOKIE);
    let raw = rawCookie;
    if (!raw) {
      try {
        raw = window.localStorage.getItem(LEAD_SNOOZE_COOKIE) || '';
      } catch {
        raw = '';
      }
    }
    if (!raw) return null;
    const n = Number(raw);
    return Number.isFinite(n) ? n : null;
  }, []);

  // Fetch config once
  useEffect(() => {
    let active = true;
    fetch(buildApiUrl('/api/leads/config/'), { cache: 'no-store' })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: LeadConfigResponse | null) => {
        if (active && data) setConfig(data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  // Trigger after delay_seconds or first scroll when eligible
  useEffect(() => {
    if (!config || open) return;
    const vid = getOrCreateVisitorId();
    const eligible = shouldShowLeadPopup({
      isAuthenticated,
      isAuthLoading,
      isEnabled: config.is_enabled,
      pathname,
      nowMs: Date.now(),
      snoozedUntilMs: readSnoozeUntil(),
      submittedFlag: isSubmittedPersisted(vid),
    });
    if (!eligible) return;

    let triggered = false;
    const triggerOpen = () => {
      if (triggered) return;
      triggered = true;
      setOpen(true);
    };

    const delayMs = Math.max(0, Number(config.delay_seconds ?? 8)) * 1000;
    const timer = window.setTimeout(triggerOpen, delayMs);
    const onScroll = () => {
      if (window.scrollY > 40) {
        triggerOpen();
      }
    };
    window.addEventListener('scroll', onScroll, { passive: true });

    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('scroll', onScroll);
    };
  }, [config, open, isAuthenticated, isAuthLoading, pathname, readSnoozeUntil, isSubmittedPersisted]);

  // Focus first input and support Escape key when open
  useEffect(() => {
    if (!open) return;
    const focusTimer = window.setTimeout(() => {
      firstInputRef.current?.focus();
    }, 50);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        handleSnoozeClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener('keydown', onKeyDown);
    };
  });

  // Keep mobile bottom sheet & Submit button above software keyboard via visualViewport
  useEffect(() => {
    if (!open || typeof window === 'undefined') return;
    const vv = window.visualViewport;
    if (!vv) return;
    const updateHeight = () => {
      setViewportMaxHeight(`${Math.max(280, Math.floor(vv.height * 0.92))}px`);
    };
    updateHeight();
    vv.addEventListener('resize', updateHeight);
    vv.addEventListener('scroll', updateHeight);
    return () => {
      vv.removeEventListener('resize', updateHeight);
      vv.removeEventListener('scroll', updateHeight);
    };
  }, [open]);

  const handleSnoozeClose = useCallback(() => {
    const days = Math.max(1, Number(config?.reask_days ?? 3));
    const until = Date.now() + days * 24 * 60 * 60 * 1000;
    writeCookie(LEAD_SNOOZE_COOKIE, String(until), days * 24 * 60 * 60);
    try {
      window.localStorage.setItem(LEAD_SNOOZE_COOKIE, String(until));
    } catch {
      // ignore
    }
    setOpen(false);
  }, [config?.reask_days]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (name.trim().length < 2) {
      setFormError('Please enter your name.');
      return;
    }
    const normPhone = normalizeIndianPhoneClient(phone);
    if (!normPhone) {
      setFormError('Please enter a valid 10-digit Indian mobile number.');
      return;
    }
    if (!isValidEmailClient(email)) {
      setFormError('Please enter a valid email address.');
      return;
    }
    if (!consent) {
      setFormError('Please agree to be contacted and accept the privacy policy.');
      return;
    }

    const vid = getOrCreateVisitorId();
    const params = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null;
    const selectedClass = config?.classes.find((c) => c.id === classId);

    setSubmitting(true);
    try {
      const res = await fetch(buildApiUrl('/api/leads/'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: name.trim(),
          phone: normPhone,
          email: email.trim().toLowerCase(),
          academic_class_id: classId || null,
          class_text: selectedClass?.name || '',
          city: city.trim(),
          interest: interest || '',
          consent_given: true,
          visitor_id: vid,
          source_page: typeof window !== 'undefined' ? window.location.pathname : '',
          utm_source: params?.get('utm_source') || '',
          utm_medium: params?.get('utm_medium') || '',
          utm_campaign: params?.get('utm_campaign') || '',
          utm_term: params?.get('utm_term') || '',
          utm_content: params?.get('utm_content') || '',
          website: websiteHp,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setFormError(data.error || 'Could not submit right now. Please try again.');
        return;
      }

      writeCookie(LEAD_SUBMITTED_COOKIE, '1', 365 * 24 * 60 * 60);
      try {
        window.localStorage.setItem(LEAD_SUBMITTED_COOKIE, '1');
        if (vid) window.localStorage.setItem(`${LEAD_SUBMITTED_COOKIE}:${vid}`, '1');
      } catch {
        // ignore
      }
      setSubmittedSuccess(true);
      window.setTimeout(() => {
        setOpen(false);
      }, 2000);
    } catch {
      setFormError('Network error. Please check your connection and try again.');
    } finally {
      setSubmitting(false);
    }
  };

  if (!open) return null;

  const interestOptions = config?.interest_options?.length
    ? config.interest_options
    : ['Books', 'Courses', 'Both', 'Not sure'];
  const classOptions = config?.classes || [];

  const inputStyle =
    'w-full min-h-[44px] px-3 py-2 rounded-[8px] bg-[#111a33] border border-[#26335a] text-base lg:text-xs text-[#f5f1e6] placeholder:text-[#8b98b8] focus:outline-none focus:border-[#fde68a]/70';

  return (
    <div
      className="fixed inset-0 z-[100] flex items-end lg:items-center justify-center bg-[rgba(4,7,18,0.68)] backdrop-blur-sm motion-reduce:transition-none"
      role="dialog"
      aria-modal="true"
      aria-labelledby="visitor-lead-dialog-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) handleSnoozeClose();
      }}
    >
      <div
        ref={dialogRef}
        style={{ maxHeight: viewportMaxHeight }}
        onTouchStart={(e) => {
          swipeStartY.current = e.touches[0]?.clientY ?? null;
        }}
        onTouchEnd={(e) => {
          if (swipeStartY.current === null) return;
          const endY = e.changedTouches[0]?.clientY ?? swipeStartY.current;
          if (endY - swipeStartY.current > 65) {
            handleSnoozeClose();
          }
          swipeStartY.current = null;
        }}
        className="w-full lg:w-[340px] bg-[#0b1226] border-t lg:border border-[rgba(250,204,21,0.35)] rounded-t-[18px] lg:rounded-[16px] shadow-[0_12px_32px_rgba(0,0,0,0.55)] flex flex-col overflow-hidden motion-reduce:transition-none"
      >
        {/* Mobile Drag Handle */}
        <div className="pt-2.5 pb-1 flex justify-center lg:hidden shrink-0">
          <div className="w-8 h-1 rounded-full bg-[#26335a]" />
        </div>

        {/* Header */}
        <div className="px-4 pt-2 lg:pt-4 pb-2 flex items-start justify-between gap-2 shrink-0">
          <div>
            <h2
              id="visitor-lead-dialog-title"
              className="font-serif text-[16px] lg:text-[17px] leading-snug text-[#f5f1e6]"
            >
              <span className="lg:hidden">Tell us about you</span>
              <span className="hidden lg:inline">Welcome! Tell us about you</span>
            </h2>
            <p className="text-[11px] text-[#94a3b8] mt-0.5">
              Free demo class, offers and book updates
            </p>
          </div>
          <button
            type="button"
            onClick={handleSnoozeClose}
            aria-label="Close popup"
            className="min-w-[44px] min-h-[44px] -mt-2 -mr-2 flex items-center justify-center text-[#8b98b8] hover:text-white rounded-lg cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {submittedSuccess ? (
          <div className="px-4 py-8 text-center space-y-2">
            <CheckCircle2 className="w-10 h-10 text-emerald-400 mx-auto" />
            <p className="font-serif text-base text-[#f5f1e6]">Thank you!</p>
            <p className="text-xs text-[#94a3b8]">
              We&apos;ve saved your details and will reach out soon.
            </p>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="flex flex-col flex-1 min-h-0">
            {/* Scrollable Fields */}
            <div className="px-4 py-1 overflow-y-auto flex-1 space-y-2">
              {/* Honeypot field */}
              <input
                type="text"
                name="website"
                tabIndex={-1}
                autoComplete="off"
                value={websiteHp}
                onChange={(e) => setWebsiteHp(e.target.value)}
                className="sr-only"
                aria-hidden="true"
              />

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-2">
                <input
                  ref={firstInputRef}
                  type="text"
                  required
                  placeholder="Name *"
                  aria-label="Name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className={inputStyle}
                />
                <input
                  type="tel"
                  required
                  inputMode="tel"
                  placeholder="Phone *"
                  aria-label="Phone"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className={inputStyle}
                />
                <input
                  type="email"
                  required
                  placeholder="Email *"
                  aria-label="Email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className={inputStyle}
                />

                {/* Mobile expander button */}
                {!showMoreMobile && (
                  <button
                    type="button"
                    onClick={() => setShowMoreMobile(true)}
                    className="lg:hidden w-full min-h-[44px] px-3 py-2 rounded-[8px] border border-dashed border-[#3a4a78] text-xs font-medium text-[#d4a73a] text-left cursor-pointer"
                  >
                    + More details (class, city, interest)
                  </button>
                )}

                <div className={`${showMoreMobile ? 'contents' : 'hidden lg:contents'}`}>
                  <select
                    aria-label="Class"
                    value={classId}
                    onChange={(e) => setClassId(e.target.value)}
                    className={inputStyle}
                  >
                    <option value="">Class</option>
                    {classOptions.map((cls) => (
                      <option key={cls.id} value={cls.id}>
                        {cls.name}
                      </option>
                    ))}
                  </select>
                  <input
                    type="text"
                    placeholder="City"
                    aria-label="City"
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    className={inputStyle}
                  />
                  <select
                    aria-label="Interest"
                    value={interest}
                    onChange={(e) => setInterest(e.target.value)}
                    className={inputStyle}
                  >
                    <option value="">Interest</option>
                    {interestOptions.map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <label className="flex items-start gap-2 pt-1 text-[11px] text-[#a5b0cc] cursor-pointer min-h-[44px]">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                  className="mt-0.5 w-4 h-4 rounded border-[#3a4a78] bg-[#111a33] accent-[#d4a73a] shrink-0"
                />
                <span>
                  I agree to be contacted and to the{' '}
                  <Link href="/privacy" className="text-[#fde68a] underline">
                    privacy policy
                  </Link>
                </span>
              </label>

              {formError && (
                <p role="alert" className="text-[11px] text-rose-400 font-medium">
                  {formError}
                </p>
              )}
            </div>

            {/* Sticky Footer kept above mobile keyboard */}
            <div className="px-4 pt-2 pb-3 lg:pb-4 shrink-0 bg-[#0b1226] space-y-1.5">
              <button
                type="submit"
                disabled={submitting}
                className="w-full min-h-[44px] rounded-[8px] bg-gradient-to-r from-[#fde68a] to-[#d4a73a] text-[#1a1405] font-semibold text-xs flex items-center justify-center gap-2 disabled:opacity-70 cursor-pointer"
              >
                {submitting && <Loader2 className="w-4 h-4 animate-spin" />}
                <span>{submitting ? 'Submitting...' : 'Submit'}</span>
              </button>
              <button
                type="button"
                onClick={handleSnoozeClose}
                className="w-full min-h-[44px] lg:min-h-[32px] text-[11px] text-[#8b98b8] hover:text-white text-center cursor-pointer"
              >
                Maybe later
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
};
