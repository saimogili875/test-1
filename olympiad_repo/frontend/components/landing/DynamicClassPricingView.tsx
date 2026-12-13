'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import {
  ArrowRight,
  Check,
  CheckCircle2,
  Clock,
  GraduationCap,
  HelpCircle,
  Layers,
  MessageCircle,
  Plus,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';

export interface CourseAddonData {
  id: string;
  item_type?: string;
  title: string;
  price: string | number;
  is_addon: boolean;
}

export interface FeatureData {
  id: string;
  text: string;
  order: number;
}

export interface CourseData {
  id: string;
  name?: string;
  title?: string;
  slug: string;
  tagline?: string;
  description?: string;
  image?: string;
  price: string | number;
  original_price?: string | number | null;
  has_live_classes?: boolean;
  display_order: number;
  is_published?: boolean;
  items?: CourseAddonData[];
  features?: FeatureData[];
}

export interface PricingCategoryData {
  id: string;
  slug: string;
  name: string;
  title?: string;
  tagline?: string;
  badge?: string;
  subtitle?: string;
  highlight_price?: string;
  order: number;
  is_published?: boolean;
  courses: CourseData[];
}

interface DynamicClassPricingViewProps {
  categories: PricingCategoryData[];
  initialSlug?: string | null;
  previewMode?: boolean;
}

export function getVisibleCategories(categories: PricingCategoryData[]): PricingCategoryData[] {
  return [...categories]
    .filter((cat) => cat.is_published !== false && Array.isArray(cat.courses) && cat.courses.some((c) => c.is_published !== false))
    .sort((a, b) => a.order - b.order);
}

export const DynamicClassPricingView: React.FC<DynamicClassPricingViewProps> = ({
  categories,
  initialSlug,
  previewMode = false,
}) => {
  const visibleCategories = useMemo(() => getVisibleCategories(categories), [categories]);
  const [selectedSlug, setSelectedSlug] = useState<string>('');
  const [selectedAddonsByCourse, setSelectedAddonsByCourse] = useState<Record<string, Record<string, boolean>>>({});
  const tablistRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (visibleCategories.length === 0) {
      setSelectedSlug('');
      return;
    }
    if (initialSlug) {
      const matched = visibleCategories.find(
        (c) => c.slug.toLowerCase() === initialSlug.toLowerCase(),
      );
      if (matched) {
        setSelectedSlug(matched.slug);
        return;
      }
    }
    setSelectedSlug((prev) =>
      visibleCategories.some((c) => c.slug === prev) ? prev : visibleCategories[0].slug,
    );
  }, [visibleCategories, initialSlug]);

  const activeCategory = useMemo(
    () => visibleCategories.find((c) => c.slug === selectedSlug) || visibleCategories[0] || null,
    [visibleCategories, selectedSlug],
  );

  const activeCourses = useMemo(() => {
    if (!activeCategory) return [];
    return [...activeCategory.courses]
      .filter((c) => c.is_published !== false)
      .sort((a, b) => a.display_order - b.display_order);
  }, [activeCategory]);

  const handleSelectTab = (slug: string) => {
    setSelectedSlug(slug);
    if (!previewMode && typeof window !== 'undefined') {
      const url = new URL(window.location.href);
      url.searchParams.set('class', slug);
      window.history.replaceState({}, '', url.toString());
    }
  };

  const handleTabKeyDown = (e: React.KeyboardEvent, idx: number) => {
    if (visibleCategories.length === 0) return;
    let nextIdx = idx;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % visibleCategories.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + visibleCategories.length) % visibleCategories.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = visibleCategories.length - 1;
    else return;

    e.preventDefault();
    const targetCat = visibleCategories[nextIdx];
    handleSelectTab(targetCat.slug);
    const btn = tablistRef.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')?.[nextIdx];
    btn?.focus();
  };

  const toggleAddon = (courseId: string, addonId: string) => {
    setSelectedAddonsByCourse((prev) => ({
      ...prev,
      [courseId]: {
        ...(prev[courseId] || {}),
        [addonId]: !prev[courseId]?.[addonId],
      },
    }));
  };

  if (visibleCategories.length === 0) {
    return null;
  }

  return (
    <div id={previewMode ? undefined : 'class-selector'}>
      <div className="text-center max-w-3xl mx-auto mb-10">
        <div className="inline-flex items-center gap-1.5 px-3.5 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-amber-500/10 text-amber-300 border border-amber-500/30 mb-3">
          <Sparkles className="w-3.5 h-3.5 text-amber-400" />
          <span>Interactive Class Curriculum Selector</span>
        </div>
        <h2 className="text-2xl sm:text-3xl md:text-4xl font-black text-white tracking-tight">
          Choose Your Class &amp; Course
        </h2>
        <p className="text-xs sm:text-sm text-slate-300 mt-2 leading-relaxed">
          Select a class tab below to explore its courses, included modules, optional add-ons, and bundle savings.
        </p>

        {/* Class tabs: wrap onto multiple rows so every tab is always visible (no horizontal scroll) */}
        <div className="relative mt-5">
          <div
            ref={tablistRef}
            role="tablist"
            aria-label="Class Selector Tabs"
            className="flex flex-wrap items-center justify-center gap-2 px-2 py-1"
          >
            {visibleCategories.map((cat, idx) => {
              const isSelected = activeCategory?.slug === cat.slug;
              const sortedCourses = [...cat.courses]
                .filter((c) => c.is_published !== false)
                .sort((a, b) => a.display_order - b.display_order);

              return (
                <button
                  key={cat.id || cat.slug}
                  role="tab"
                  id={`tab-class-${cat.slug}`}
                  aria-selected={isSelected}
                  aria-controls={`panel-class-${cat.slug}`}
                  tabIndex={isSelected ? 0 : -1}
                  type="button"
                  onClick={() => handleSelectTab(cat.slug)}
                  onKeyDown={(e) => handleTabKeyDown(e, idx)}
                  className={`px-3 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-all duration-300 flex items-center justify-center gap-1.5 cursor-pointer ${
                    isSelected
                      ? 'bg-amber-400 text-slate-950 shadow-xl shadow-amber-400/20 ring-2 ring-amber-400/50'
                      : 'bg-slate-900/90 text-slate-300 hover:text-white border border-slate-800 hover:border-slate-700'
                  }`}
                >
                  <GraduationCap className="w-4 h-4 shrink-0" />
                  <span>{cat.name || cat.title}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Active Category Courses */}
      {activeCategory && (
        <div
          id={`panel-class-${activeCategory.slug}`}
          role="tabpanel"
          aria-labelledby={`tab-class-${activeCategory.slug}`}
          className="space-y-8"
        >
          {activeCourses.map((course) => {
            const courseTitle = course.name || course.title || '';
            const items = Array.isArray(course.items) ? course.items : [];
            const includedItems = items.filter((i) => !i.is_addon);
            const addonItems = items.filter((i) => i.is_addon);
            const courseSelectedAddons = selectedAddonsByCourse[course.id] || {};

            const basePrice = Number(course.price || 0);
            const addonsTotal = addonItems.reduce(
              (sum, a) => (courseSelectedAddons[a.id] ? sum + Number(a.price || 0) : sum),
              0,
            );
            const finalTotalPrice = basePrice + addonsTotal;
            const rawOriginalPrice =
              course.original_price != null && Number(course.original_price) > basePrice
                ? Number(course.original_price)
                : null;
            const savedPercent =
              rawOriginalPrice && rawOriginalPrice > 0
                ? Math.round(((rawOriginalPrice - basePrice) / rawOriginalPrice) * 100)
                : 0;
            const includedItemsTotalValue = includedItems.reduce((sum, i) => sum + Number(i.price || 0), 0);

            return (
              <div
                key={course.id || course.slug}
                className="rounded-3xl bg-[#0B1120] border border-amber-500/30 p-6 sm:p-8 lg:p-10 shadow-2xl relative overflow-hidden"
              >
                <div className="absolute top-0 right-0 w-96 h-96 bg-amber-500/5 rounded-full blur-3xl pointer-events-none" />

                <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 items-start relative z-10">
                  {/* Left 2 Cols: Details, Included Modules & Optional Addons */}
                  <div className="lg:col-span-2 space-y-6">
                    <div>
                      <div className="flex items-center gap-3 flex-wrap">
                        <span className="px-3 py-1 rounded-full text-xs font-black uppercase tracking-wider bg-amber-400 text-slate-950 shadow">
                          {activeCategory.name || activeCategory.title}
                        </span>
                        {activeCategory.subtitle && (
                          <span className="text-xs font-semibold text-slate-400">
                            {activeCategory.subtitle}
                          </span>
                        )}
                        {course.has_live_classes ? (
                          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                            Live Interactive
                          </span>
                        ) : (
                          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-blue-500/20 text-blue-300 border border-blue-500/30">
                            Self-Paced 24/7 Access
                          </span>
                        )}
                      </div>
                      <h3 className="text-2xl sm:text-3xl font-extrabold text-white mt-3">
                        {courseTitle}
                      </h3>
                      {(course.description || course.tagline) && (
                        <p className="text-sm text-slate-300 mt-2 leading-relaxed">
                          {course.description || course.tagline}
                        </p>
                      )}
                    </div>

                    {/* Included Modules */}
                    {includedItems.length > 0 && (
                      <div>
                        <div className="text-xs font-bold uppercase tracking-wider text-amber-300 flex items-center justify-between gap-1.5 mb-3">
                          <div className="flex items-center gap-1.5">
                            <Layers className="w-4 h-4 text-amber-400" />
                            <span>Included Curriculum Modules ({includedItems.length})</span>
                          </div>
                          {includedItemsTotalValue > 0 && (
                            <span className="text-[11px] text-slate-400 font-normal">
                              Individual value: ₹{includedItemsTotalValue.toLocaleString('en-IN')}
                            </span>
                          )}
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                          {includedItems.map((item, i) => (
                            <div
                              key={item.id || i}
                              className="flex items-center justify-between p-3.5 rounded-2xl bg-slate-950/80 border border-slate-800 text-xs hover:border-slate-700 transition-colors"
                            >
                              <div className="flex items-center gap-2.5 text-slate-200">
                                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                                <span className="font-semibold">{item.title}</span>
                              </div>
                              {Number(item.price || 0) > 0 && (
                                <span className="text-amber-300 font-bold ml-2 shrink-0">
                                  ₹{Number(item.price).toLocaleString('en-IN')}
                                </span>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Optional Add-ons */}
                    {addonItems.length > 0 && (
                      <div className="p-5 rounded-2xl bg-slate-950/90 border border-indigo-500/30 space-y-3">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <Plus className="w-4 h-4 text-indigo-400" />
                            <h4 className="text-xs font-bold uppercase tracking-wider text-indigo-300">
                              Optional Recommended Add-ons
                            </h4>
                          </div>
                          <span className="text-[11px] text-slate-400">Add to your bundle</span>
                        </div>

                        <div className="space-y-2">
                          {addonItems.map((addon) => {
                            const isChecked = Boolean(courseSelectedAddons[addon.id]);
                            return (
                              <label
                                key={addon.id}
                                className={`flex items-center justify-between p-3 rounded-xl border text-xs cursor-pointer transition-all ${
                                  isChecked
                                    ? 'bg-indigo-950/40 border-indigo-400/60 text-white'
                                    : 'bg-slate-900/60 border-slate-800 text-slate-300 hover:border-slate-700'
                                }`}
                              >
                                <div className="flex items-center gap-3">
                                  <input
                                    type="checkbox"
                                    checked={isChecked}
                                    onChange={() => toggleAddon(course.id, addon.id)}
                                    className="w-4 h-4 rounded border-slate-700 text-amber-400 focus:ring-amber-400/30 bg-slate-900"
                                  />
                                  <span className="font-semibold">{addon.title}</span>
                                </div>
                                <span className="text-amber-300 font-bold ml-3 shrink-0">
                                  +₹{Number(addon.price || 0).toLocaleString('en-IN')}
                                </span>
                              </label>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {/* Features */}
                    {Array.isArray(course.features) && course.features.length > 0 && (
                      <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-slate-300">
                        {course.features.map((feat, idx) => (
                          <li key={feat.id || idx} className="flex items-start gap-2">
                            <span className="text-amber-400 font-bold">✓</span>
                            <span>{feat.text}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {/* Right Col: Price & Enroll */}
                  <div className="lg:sticky lg:top-24 rounded-2xl bg-slate-950/95 border border-slate-800 p-6 space-y-5 text-center shadow-2xl flex flex-col justify-between">
                    <div>
                      <div className="text-[11px] uppercase font-extrabold tracking-wider text-slate-400">
                        Complete Pack Price
                      </div>

                      <div className="flex items-baseline justify-center gap-2 mt-2 flex-wrap">
                        <span className="text-4xl sm:text-5xl font-black text-amber-400">
                          {finalTotalPrice <= 0 ? 'Free' : `₹${finalTotalPrice.toLocaleString('en-IN')}`}
                        </span>
                        {rawOriginalPrice && (
                          <span className="text-lg text-slate-500 line-through">
                            ₹{rawOriginalPrice.toLocaleString('en-IN')}
                          </span>
                        )}
                      </div>

                      {savedPercent > 0 && (
                        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-xs font-bold mt-3">
                          <Check className="w-3.5 h-3.5" />
                          <span>Save {savedPercent}%</span>
                        </div>
                      )}

                      <div className="mt-5 p-3 rounded-xl bg-slate-900 border border-slate-800/80 text-left space-y-2 text-xs text-slate-300">
                        <div className="flex items-center gap-2">
                          <Clock className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                          <span>24/7 Self-Paced Learning Access</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                          <span>Full Solutions for Every Test Paper</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <MessageCircle className="w-3.5 h-3.5 text-sky-400 shrink-0" />
                          <span>WhatsApp Doubt Support Desk</span>
                        </div>
                      </div>
                    </div>

                    <div className="space-y-2.5 pt-2">
                      <Link
                        href={`/courses/${course.slug}`}
                        onClick={(e) => {
                          if (previewMode) e.preventDefault();
                        }}
                        className="landing-btn btn-gold w-full text-center flex items-center justify-center gap-2 py-3"
                      >
                        <span>Enroll Now</span>
                        <ArrowRight className="w-4 h-4" />
                      </Link>

                      <a
                        href={`https://wa.me/919382557693?text=${encodeURIComponent(
                          `Hi, I have questions about ${courseTitle}`,
                        )}`}
                        target="_blank"
                        rel="noopener noreferrer"
                        onClick={(e) => {
                          if (previewMode) e.preventDefault();
                        }}
                        className="landing-btn btn-glass btn-sm w-full text-center flex items-center justify-center gap-2"
                      >
                        <HelpCircle className="w-3.5 h-3.5" />
                        <span>Ask Academic Desk on WhatsApp</span>
                      </a>
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
