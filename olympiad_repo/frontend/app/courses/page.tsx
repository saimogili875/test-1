'use client';

import React, { useEffect, useState, useMemo } from 'react';
import Link from 'next/link';
import Image from 'next/image';
import * as Sentry from '@sentry/nextjs';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import {
  GraduationCap,
  CheckCircle2,
  Calendar,
  Lock,
  ArrowRight,
  BookOpen,
  AlertCircle,
  CreditCard,
  Check,
  RefreshCw,
} from 'lucide-react';
import { ApiError, buildApiUrl } from '@/lib/api-client';
import { getVisibleCategories, PricingCategoryData } from '@/components/landing/DynamicClassPricingView';
import { fetchAllPages } from '@/lib/api-utils';
import { useAuth } from '@/hooks/use-auth';
import { useEnrollment } from '@/hooks/use-enrollment';
import { EnrollmentModal } from '@/components/home/enrollment-modal';

interface CourseData {
  id: string;
  title: string;
  slug: string;
  subtitle?: string;
  description?: string;
  thumbnail_url?: string;
  image?: string;
  exam_name?: string;
  exam_type?: string;
  price: string | number;
  original_price: string | number;
  discount_badge?: string;
  is_free: boolean;
  features?: string[];
  start_date?: string | null;
  end_date?: string | null;
  allow_self_enrollment: boolean;
  is_enrolled: boolean;
  classes?: Array<{ id: number; name: string }>;
  subjects?: Array<{ id: number; name: string }>;
}

type FilterChip = 'all' | 'enrolled' | 'free' | 'paid';

export default function CoursesCatalogPage() {
  const { isAuthenticated, isLoading: isAuthLoading } = useAuth();
  const { enroll } = useEnrollment();
  const [courses, setCourses] = useState<CourseData[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);
  const [activeFilter, setActiveFilter] = useState<FilterChip>('all');
  const [classCategories, setClassCategories] = useState<PricingCategoryData[]>([]);
  const [selectedClassSlug, setSelectedClassSlug] = useState<string>('all');
  const [enrollingCourseId, setEnrollingCourseId] = useState<string | null>(null);

  // Enrollment modal state
  const [enrollModalTarget, setEnrollModalTarget] = useState<CourseData | null>(null);
  const [failedThumbs, setFailedThumbs] = useState<Record<string, boolean>>({});

  const fetchCourses = async () => {
    setIsLoading(true);
    try {
      // Query page_size=100 and follow pagination until complete
      const data = await fetchAllPages<CourseData>('/courses/?page_size=100');
      setCourses(data);
      setFeedback(null);
    } catch (err: unknown) {
      let friendlyMessage = 'Failed to load courses from database.';
      let statusCode = 0;

      if (err instanceof ApiError) {
        statusCode = err.status;
        if (err.status === 401) {
          friendlyMessage = 'Please sign in again to view your courses.';
        } else if (err.status === 403) {
          friendlyMessage = 'You do not have permission to access course programs.';
        } else if (err.status === 429) {
          friendlyMessage = 'Too many requests. Please try again in a minute.';
        } else if (err.status >= 500) {
          friendlyMessage = 'Server problem encountered. Our team has been notified.';
        }
      } else if (err instanceof Error) {
        const lower = err.message.toLowerCase();
        if (lower.includes('network') || lower.includes('timeout') || lower.includes('failed to fetch')) {
          friendlyMessage = 'Cannot reach the server. Please check your internet connection.';
        }
      }

      console.error('[Courses] GET /api/courses/ error:', {
        status: statusCode,
        endpoint: '/api/courses/',
        error: err,
      });

      try {
        Sentry.captureException(err, {
          tags: {
            endpoint: '/api/courses/',
            status: statusCode,
          },
        });
      } catch {
        // Safe fallback if Sentry client is not initialized
      }

      setFeedback({ type: 'error', message: friendlyMessage });
      // Note: we keep previous courses state visible on failure!
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const q = new URLSearchParams(window.location.search).get('class');
      if (q) setSelectedClassSlug(q.trim());
    }
    fetch(buildApiUrl('/api/pricing/categories/'), { cache: 'no-store' })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: PricingCategoryData[] | null) => {
        if (Array.isArray(data)) {
          setClassCategories(getVisibleCategories(data));
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    // Wait until auth is ready before fetching courses
    if (!isAuthLoading) {
      fetchCourses();
    }
  }, [isAuthLoading]);

  const activeClassCategory = useMemo(
    () => classCategories.find((c) => c.slug.toLowerCase() === selectedClassSlug.toLowerCase()) || null,
    [classCategories, selectedClassSlug],
  );

  const filteredCourses = useMemo(() => {
    const allowedSlugs = activeClassCategory
      ? new Map(activeClassCategory.courses.map((c, idx) => [c.slug, c.display_order ?? idx + 1]))
      : null;

    const list = courses.filter((c) => {
      if (allowedSlugs && !allowedSlugs.has(c.slug)) return false;
      const priceNum = Number(c.price) || 0;
      const isFree = priceNum <= 0;

      if (activeFilter === 'enrolled') return c.is_enrolled;
      if (activeFilter === 'free') return isFree;
      if (activeFilter === 'paid') return !isFree;
      return true;
    });

    if (allowedSlugs) {
      return [...list].sort(
        (a, b) => (allowedSlugs.get(a.slug) ?? 9999) - (allowedSlugs.get(b.slug) ?? 9999),
      );
    }
    return list;
  }, [courses, activeFilter, activeClassCategory]);

  const handleSelfEnroll = async (course: CourseData) => {
    if (!course.allow_self_enrollment) {
      setFeedback({
        type: 'error',
        message: 'Direct self-enrollment is disabled for this course. Please contact administration to enroll manually.',
      });
      return;
    }

    if (!isAuthenticated) {
      window.location.href = '/sign-in?redirect_url=/courses';
      return;
    }

    const priceNum = Number(course.price) || 0;
    const isFree = priceNum <= 0;

    if (isFree) {
      // One-tap free enrollment
      setEnrollingCourseId(course.id);
      setFeedback(null);
      try {
        const res = await enroll(course.id);
        if (res.success) {
          setFeedback({
            type: 'success',
            message: res.alreadyEnrolled
              ? `You are already enrolled in ${course.title}.`
              : `Successfully enrolled in ${course.title}! You can now open the course.`,
          });
          await fetchCourses();
        } else if (res.paymentRequired) {
          setEnrollModalTarget(course);
        } else {
          setFeedback({
            type: 'error',
            message: res.error || 'Could not enroll in course. Please try again.',
          });
        }
      } catch (err: unknown) {
        const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Failed to enroll.';
        setFeedback({ type: 'error', message: msg });
      } finally {
        setEnrollingCourseId(null);
      }
      return;
    }

    setEnrollModalTarget(course);
  };

  return (
    <div className="space-y-6 max-w-6xl mx-auto pb-16 font-sans">
      {/* Header */}
      <div>
        <h1 className="font-heading text-2xl sm:text-3xl font-extrabold tracking-tight text-[#101828] dark:text-slate-100 flex items-center gap-2.5">
          <GraduationCap className="w-7 h-7 sm:w-8 sm:h-8 text-[#2B2FB8] dark:text-blue-400" />
          <span>JEE Academic Courses</span>
        </h1>
        <p className="text-xs sm:text-sm text-[#5B6475] dark:text-slate-400 mt-1 max-w-2xl leading-relaxed">
          Structured JEE Main and Advanced courses crafted by expert faculty. Enroll to access live classes, curriculum modules, and computer-based mock tests.
        </p>
      </div>

      {/* Class / Category Tabs (from Admin Order & Display) */}
      {classCategories.length > 0 && (
        <div
          role="tablist"
          aria-label="Filter Courses by Class"
          className="flex items-center gap-2 overflow-x-auto pb-1 no-scrollbar"
        >
          <button
            type="button"
            role="tab"
            aria-selected={selectedClassSlug === 'all'}
            onClick={() => setSelectedClassSlug('all')}
            className={`px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold transition-all shrink-0 min-h-[40px] ${
              selectedClassSlug === 'all'
                ? 'bg-amber-400 text-slate-950 font-bold shadow-sm'
                : 'bg-white dark:bg-slate-900 text-[#5B6475] dark:text-slate-300 border border-[#E3E7EE] dark:border-slate-800 hover:border-amber-400'
            }`}
          >
            All Classes
          </button>
          {classCategories.map((cat) => {
            const isSelected = activeClassCategory?.slug === cat.slug;
            return (
              <button
                key={cat.id || cat.slug}
                type="button"
                role="tab"
                aria-selected={isSelected}
                onClick={() => setSelectedClassSlug(cat.slug)}
                className={`px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold transition-all shrink-0 min-h-[40px] ${
                  isSelected
                    ? 'bg-amber-400 text-slate-950 font-bold shadow-sm'
                    : 'bg-white dark:bg-slate-900 text-[#5B6475] dark:text-slate-300 border border-[#E3E7EE] dark:border-slate-800 hover:border-amber-400'
                }`}
              >
                {cat.name}
              </button>
            );
          })}
        </div>
      )}

      {/* Filter Chips */}
      <div className="flex items-center gap-2 overflow-x-auto pb-1 no-scrollbar">
        {[
          { key: 'all', label: 'All Programs' },
          { key: 'enrolled', label: 'My Courses' },
          { key: 'free', label: 'Free Courses' },
          { key: 'paid', label: 'Paid Programs' },
        ].map((chip) => (
          <button
            key={chip.key}
            type="button"
            onClick={() => setActiveFilter(chip.key as FilterChip)}
            className={`px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold transition-all shrink-0 min-h-[44px] flex items-center gap-1.5 ${activeFilter === chip.key
              ? 'bg-[#2B2FB8] text-white shadow-md shadow-[#2B2FB8]/20'
              : 'bg-white dark:bg-slate-900 text-[#5B6475] dark:text-slate-300 border border-[#E3E7EE] dark:border-slate-800 hover:border-[#2B2FB8]'
              }`}
          >
            <span>{chip.label}</span>
          </button>
        ))}
      </div>

      {feedback && (
        <div
          className={`p-4 rounded-xl flex items-center justify-between gap-3 text-sm border ${feedback.type === 'success'
            ? 'bg-emerald-500/10 border-emerald-500/20 text-emerald-400'
            : 'bg-rose-500/10 border-rose-500/20 text-rose-400'
            }`}
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{feedback.message}</span>
          </div>
          <div className="flex items-center gap-2">
            {feedback.type === 'error' && (
              <button
                type="button"
                onClick={fetchCourses}
                disabled={isLoading}
                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold shadow-sm transition-all disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
                <span>Retry</span>
              </button>
            )}
            <button
              onClick={() => setFeedback(null)}
              className="text-xs uppercase opacity-70 hover:opacity-100 min-h-[32px] px-2 flex items-center"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {activeFilter === 'all' && (
        <div className="pt-6 pb-2 border-b border-[#E3E7EE] dark:border-slate-800">
          <h2 className="text-xl sm:text-2xl font-extrabold text-[#101828] dark:text-white tracking-tight">
            Academic Video Courses & Programs
          </h2>
          <p className="text-xs sm:text-sm text-[#5B6475] dark:text-slate-400 mt-1">
            Full-year live immersion & recorded lecture programs for JEE preparation.
          </p>
        </div>
      )}

          {isLoading ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 sm:gap-8 pt-4">
              {[1, 2, 3, 4].map((n) => (
                <div
                  key={n}
                  className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden animate-pulse"
                >
                  <div className="aspect-video w-full bg-slate-200 dark:bg-slate-800" />
                  <div className="p-5 sm:p-6 space-y-3">
                    <div className="h-6 w-3/4 bg-slate-200 dark:bg-slate-800 rounded-lg" />
                    <div className="h-4 w-1/2 bg-slate-200 dark:bg-slate-800 rounded-lg" />
                    <div className="h-10 w-full bg-slate-200 dark:bg-slate-800 rounded-xl mt-4" />
                  </div>
                </div>
              ))}
            </div>
          ) : filteredCourses.length === 0 ? (
            <Card className="p-10 text-center bg-white dark:bg-slate-900 border-[#E3E7EE] dark:border-slate-800 space-y-3">
              <BookOpen className="w-12 h-12 text-slate-400 mx-auto" />
              <h3 className="font-heading text-base font-bold text-[#101828] dark:text-slate-200">
                {activeFilter === 'enrolled'
                  ? (isAuthenticated ? 'You have no enrolled courses yet' : 'Sign in to view your enrolled courses')
                  : 'No Courses Found'}
              </h3>
              <p className="text-xs text-[#5B6475] dark:text-slate-400 max-w-sm mx-auto">
                {activeFilter === 'enrolled'
                  ? (isAuthenticated
                    ? 'Select any course below to begin learning or purchase a course.'
                    : 'Sign in with your student account to access your enrolled programs.')
                  : 'Faculty and administrators will publish upcoming JEE courses here.'}
              </p>
              {activeFilter === 'enrolled' && !isAuthenticated ? (
                <Link
                  href="/sign-in?redirect_url=/courses"
                  className="inline-flex items-center gap-1.5 text-xs font-bold text-[#2B2FB8] dark:text-blue-400 underline pt-2"
                >
                  Sign in now
                </Link>
              ) : activeFilter !== 'all' && (
                <button
                  onClick={() => setActiveFilter('all')}
                  className="text-xs font-bold text-[#2B2FB8] dark:text-blue-400 underline pt-2"
                >
                  View all courses
                </button>
              )}
            </Card>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 sm:gap-8">
              {filteredCourses.map((course) => {
                const priceNum = Number(course.price) || 0;
                const originalPriceNum = Number(course.original_price) || 0;
                const isFree = priceNum <= 0;
                const thumbSrc = failedThumbs[course.id]
                  ? '/images/hero/slide-1.jpg'
                  : (course.thumbnail_url || course.image || '/images/hero/slide-1.jpg');

                return (
                  <Card
                    key={course.id}
                    className="overflow-hidden bg-white dark:bg-slate-900/90 border-[#E3E7EE] dark:border-slate-800 flex flex-col justify-between shadow-md hover:border-[#2B2FB8] transition-all rounded-2xl"
                  >
                    <div>
                      {/* Thumbnail Banner */}
                      <div className="relative aspect-video w-full overflow-hidden bg-slate-950 border-b border-slate-800">
                        <Image
                          src={thumbSrc}
                          alt={course.title}
                          fill
                          className="object-cover"
                          onError={() => setFailedThumbs((prev) => ({ ...prev, [course.id]: true }))}
                        />
                        <div className="absolute inset-0 bg-gradient-to-t from-slate-950/80 via-slate-950/20 to-transparent" />
                      </div>

                      {/* Body Content */}
                      <div className="p-5 sm:p-6 space-y-3">
                        <div className="space-y-1">
                          <h3 className="font-heading text-lg sm:text-xl font-bold text-[#101828] dark:text-slate-100">
                            {course.title}
                          </h3>
                          {course.subtitle && (
                            <p className="text-xs text-[#5B6475] dark:text-slate-400 font-medium">
                              {course.subtitle}
                            </p>
                          )}
                        </div>

                        {course.description && (
                          <p className="text-xs text-[#5B6475] dark:text-slate-300 leading-relaxed line-clamp-3">
                            {course.description}
                          </p>
                        )}

                        {/* Features list */}
                        {course.features && course.features.length > 0 && (
                          <div className="space-y-1.5 pt-2 border-t border-[#E3E7EE] dark:border-slate-800">
                            <span className="text-[10px] font-bold uppercase tracking-wider text-[#5B6475] dark:text-slate-500">
                              Included in Course
                            </span>
                            <div className="space-y-1">
                              {course.features.slice(0, 3).map((f, idx) => (
                                <div key={idx} className="flex items-center gap-2 text-xs text-[#101828] dark:text-slate-300">
                                  <CheckCircle2 className="w-3.5 h-3.5 text-[#2B2FB8] dark:text-blue-400 shrink-0" />
                                  <span className="line-clamp-1">{f}</span>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        {/* Dates */}
                        {course.start_date && (
                          <div className="flex items-center gap-2 text-xs text-[#5B6475] dark:text-slate-400 font-mono pt-1">
                            <Calendar className="w-3.5 h-3.5 text-[#5B6475]" />
                            <span>Starts: {new Date(course.start_date).toLocaleDateString()}</span>
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Footer Pricing & CTA */}
                    <div className="p-5 sm:p-6 pt-0 border-t border-[#E3E7EE] dark:border-slate-800/80 mt-4 flex items-center justify-between gap-4">
                      <div>
                        <div className="text-lg font-black text-[#101828] dark:text-white">
                          {isFree ? 'FREE' : `₹${priceNum}`}
                        </div>
                        {originalPriceNum > priceNum && (
                          <div className="text-xs text-slate-400 line-through">₹{originalPriceNum}</div>
                        )}
                      </div>

                        {course.is_enrolled ? (
                          <Link
                            href="/learn"
                            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-xs sm:text-sm transition-all shadow-md shadow-emerald-600/20 min-h-[44px]"
                          >
                            <Check className="w-4 h-4" />
                            <span>Open Course</span>
                          </Link>
                        ) : course.allow_self_enrollment ? (
                          <Button
                            onClick={() => handleSelfEnroll(course)}
                            disabled={enrollingCourseId === course.id}
                            className={
                              !isFree
                                ? "bg-[#2B2FB8] hover:bg-[#232799] text-white text-xs sm:text-sm font-bold gap-2 px-5 py-2.5 shadow-md shadow-[#2B2FB8]/20 min-h-[44px]"
                                : "bg-emerald-600 hover:bg-emerald-500 text-white text-xs sm:text-sm font-bold gap-2 px-5 py-2.5 shadow-md shadow-emerald-600/20 min-h-[44px]"
                            }
                          >
                            {!isFree ? (
                              <>
                                <CreditCard className="w-4 h-4" />
                                <span>Buy Now (₹{priceNum})</span>
                              </>
                            ) : (
                              <>
                                <span>{enrollingCourseId === course.id ? 'Enrolling...' : 'Enroll Free'}</span>
                                <ArrowRight className="w-4 h-4" />
                              </>
                            )}
                          </Button>
                        ) : (
                          <span className="text-xs font-medium text-slate-400">Admin Managed</span>
                        )}
                    </div>
                  </Card>
                      );
              })}
                    </div>
          )}

      {/* Enrollment Modal */ }
      { enrollModalTarget && (
                  <EnrollmentModal
                    isOpen={Boolean(enrollModalTarget)}
                    onClose={() => {
                      setEnrollModalTarget(null);
                      fetchCourses();
                    }}
                    courseTitle={enrollModalTarget.title}
                    courseSubtitle={enrollModalTarget.subtitle}
                    courseId={enrollModalTarget.id}
                    price={enrollModalTarget.price}
                    isFree={(Number(enrollModalTarget.price) || 0) <= 0}
                  />
                )}
            </div>
          );
}
