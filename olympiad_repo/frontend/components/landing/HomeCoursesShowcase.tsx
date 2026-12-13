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

export interface HomeCourseModuleItem {
  id: string;
  addon_type: string;
  title: string;
  price: string | number;
}

export interface HomeCourseFeatureItem {
  id: string;
  text: string;
  order: number;
}

export interface HomeCourseItemData {
  id: string;
  slug: string;
  name: string;
  tagline?: string;
  description?: string;
  has_live_classes?: boolean;
  price: string | number;
  original_price?: string | number | null;
  individual_value?: string | number;
  you_save?: string | number;
  savings_percent?: number;
  position?: number | null;
  modules: HomeCourseModuleItem[];
  addons: HomeCourseModuleItem[];
  features: HomeCourseFeatureItem[];
}

export interface HomeCourseClassData {
  id: string;
  academic_class_id?: string;
  name: string;
  slug: string;
  position: number;
  courses: HomeCourseItemData[];
}

export interface HomeCoursesSettingsData {
  badge: string;
  heading: string;
  description: string;
  whatsapp_number: string;
  whatsapp_message_template: string;
  is_enabled: boolean;
}

interface HomeCoursesShowcaseProps {
  settings: HomeCoursesSettingsData;
  classes: HomeCourseClassData[];
  initialSlug?: string | null;
  previewMode?: boolean;
}

export function formatWhatsappUrl(
  number: string,
  template: string,
  className: string,
  courseName: string,
  price: number,
): string {
  const digits = (number || '').replace(/\D/g, '');
  const msg = (template || 'Hi, I want to enroll in {class_name} ({course_name}) for ₹{price}')
    .replace(/\{class_name\}/g, className)
    .replace(/\{course_name\}/g, courseName)
    .replace(/\{price\}/g, String(price));
  return `https://wa.me/${digits}?text=${encodeURIComponent(msg)}`;
}

/** "Class 6" -> "Class 6th" (display only; underlying class name is unchanged). */
export function formatClassLabel(name: string): string {
  const m = /^\s*class\s+(\d+)\s*$/i.exec(name || '');
  if (!m) return name;
  const n = Number(m[1]);
  const mod100 = n % 100;
  const suffix =
    mod100 >= 11 && mod100 <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] || 'th';
  return `Class ${n}${suffix}`;
}

export const HomeCoursesShowcase: React.FC<HomeCoursesShowcaseProps> = ({
  settings,
  classes,
  initialSlug,
  previewMode = false,
}) => {
  const visibleClasses = useMemo(
    () =>
      [...classes]
        .filter((c) => Array.isArray(c.courses) && c.courses.length > 0)
        .sort((a, b) => a.position - b.position),
    [classes],
  );

  const [selectedSlug, setSelectedSlug] = useState<string>('');
  const [selectedAddonsByCourse, setSelectedAddonsByCourse] = useState<Record<string, Record<string, boolean>>>({});
  const tablistRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (visibleClasses.length === 0) {
      setSelectedSlug('');
      return;
    }
    if (initialSlug) {
      const matched = visibleClasses.find(
        (c) => c.slug.toLowerCase() === initialSlug.toLowerCase(),
      );
      if (matched) {
        setSelectedSlug(matched.slug);
        return;
      }
    }
    setSelectedSlug((prev) =>
      visibleClasses.some((c) => c.slug === prev) ? prev : visibleClasses[0].slug,
    );
  }, [visibleClasses, initialSlug]);

  const activeClass = useMemo(
    () => visibleClasses.find((c) => c.slug === selectedSlug) || visibleClasses[0] || null,
    [visibleClasses, selectedSlug],
  );

  const handleSelectTab = (slug: string) => {
    setSelectedSlug(slug);
    if (!previewMode && typeof window !== 'undefined') {
      const url = new URL(window.location.href);
      url.searchParams.set('class', slug);
      window.history.replaceState({}, '', url.toString());
    }
  };

  const handleTabKeyDown = (e: React.KeyboardEvent, idx: number) => {
    if (visibleClasses.length === 0) return;
    let nextIdx = idx;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % visibleClasses.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + visibleClasses.length) % visibleClasses.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = visibleClasses.length - 1;
    else return;

    e.preventDefault();
    const target = visibleClasses[nextIdx];
    handleSelectTab(target.slug);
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

  if (!settings.is_enabled || visibleClasses.length === 0) {
    return null;
  }

  return (
    <div id={previewMode ? undefined : 'class-selector'}>
      <div className="text-center max-w-3xl mx-auto mb-10">
        {settings.badge && (
          <div className="inline-flex items-center gap-1.5 px-3.5 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-amber-500/10 text-amber-300 border border-amber-500/30 mb-3">
            <Sparkles className="w-3.5 h-3.5 text-amber-400" />
            <span>{settings.badge}</span>
          </div>
        )}
        {settings.heading && (
          <h2 className="text-2xl sm:text-3xl md:text-4xl font-black text-white tracking-tight">
            {settings.heading}
          </h2>
        )}
        {settings.description && (
          <p className="text-xs sm:text-sm text-slate-300 mt-1 leading-relaxed line-clamp-2">
            {settings.description}
          </p>
        )}

        {/* Fixed class tabs (no horizontal scroll) */}
        <div className="relative mt-5">
          <div
            ref={tablistRef}
            role="tablist"
            aria-label="Class Selector Tabs"
            className="grid grid-cols-3 sm:grid-cols-4 md:flex md:flex-wrap md:justify-center gap-2 px-2 py-1"
          >
            {visibleClasses.map((cls, idx) => {
              const isSelected = activeClass?.slug === cls.slug;
              return (
                <button
                  key={cls.id || cls.slug}
                  role="tab"
                  id={`tab-class-${cls.slug}`}
                  aria-selected={isSelected}
                  aria-controls={`panel-class-${cls.slug}`}
                  tabIndex={isSelected ? 0 : -1}
                  type="button"
                  onClick={() => handleSelectTab(cls.slug)}
                  onKeyDown={(e) => handleTabKeyDown(e, idx)}
                  className={`px-2 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold whitespace-nowrap transition-all duration-300 flex items-center justify-center gap-1.5 cursor-pointer ${
                    isSelected
                      ? 'bg-amber-400 text-slate-950 shadow-xl shadow-amber-400/20 ring-2 ring-amber-400/50'
                      : 'bg-slate-900/90 text-slate-300 hover:text-white border border-slate-800 hover:border-slate-700'
                  }`}
                >
                  <GraduationCap className="w-4 h-4 shrink-0 hidden sm:block" />
                  <span>{formatClassLabel(cls.name)}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Active Class Stacked Course Cards */}
      {activeClass && (
        <div
          id={`panel-class-${activeClass.slug}`}
          role="tabpanel"
          aria-labelledby={`tab-class-${activeClass.slug}`}
          className="space-y-4 mt-4"
        >
          {activeClass.courses.map((course) => {
            const basePrice = Number(course.price || 0);
            const courseAddonsSelected = selectedAddonsByCourse[course.id] || {};
            const addonsTotal = (course.addons || []).reduce(
              (sum, a) => (courseAddonsSelected[a.id] ? sum + Number(a.price || 0) : sum),
              0,
            );
            const finalTotalPrice = basePrice + addonsTotal;
            const rawOriginalPrice = course.original_price ? Number(course.original_price) : null;
            const individualValue = Number(course.individual_value || 0);
            const youSave = Number(course.you_save || 0);
            const waUrl = formatWhatsappUrl(
              settings.whatsapp_number,
              settings.whatsapp_message_template,
              activeClass.name,
              course.name,
              finalTotalPrice,
            );

            return (
              <div
                key={course.id || course.slug}
                className="rounded-3xl bg-[#0B1120] border border-amber-500/30 p-4 sm:p-5 lg:p-6 shadow-2xl relative overflow-hidden"
              >
                <div className="absolute top-0 right-0 w-96 h-96 bg-amber-500/5 rounded-full blur-3xl pointer-events-none" />

                <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start relative z-10">
                  <div className="lg:col-span-2 space-y-3">
                    <div>
                      <div className="flex items-center gap-3 flex-wrap">
                        <span className="px-3 py-1 rounded-full text-xs font-black uppercase tracking-wider bg-amber-400 text-slate-950 shadow">
                          {formatClassLabel(activeClass.name)}
                        </span>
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
                      <h3 className="text-xl sm:text-2xl font-extrabold text-white mt-2">
                        {course.name}
                      </h3>
                      {(course.description || course.tagline) && (
                        <p className="text-sm text-slate-300 mt-2 leading-relaxed">
                          {course.description || course.tagline}
                        </p>
                      )}
                    </div>

                    {/* Included Curriculum Modules */}
                    {course.modules && course.modules.length > 0 && (
                      <div>
                        <div className="text-xs font-bold uppercase tracking-wider text-amber-300 flex items-center justify-between gap-1.5 mb-3">
                          <div className="flex items-center gap-1.5">
                            <Layers className="w-4 h-4 text-amber-400" />
                            <span>Included Curriculum Modules ({course.modules.length} items)</span>
                          </div>
                          {individualValue > 0 && (
                            <span className="text-[11px] text-slate-400 font-normal">
                              Individual value: ₹{individualValue.toLocaleString('en-IN')}
                            </span>
                          )}
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-[190px] overflow-y-auto pr-1">
                          {course.modules.map((mod) => (
                            <div
                              key={mod.id}
                              className="flex items-center justify-between p-2.5 rounded-xl bg-slate-950/80 border border-slate-800 text-xs hover:border-slate-700 transition-colors"
                            >
                              <div className="flex items-center gap-2.5 text-slate-200">
                                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                                <span className="font-semibold">{mod.title}</span>
                              </div>
                              <span className="text-amber-300 font-bold ml-2 shrink-0">
                                ₹{Number(mod.price || 0).toLocaleString('en-IN')}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Optional Add-ons */}
                    {course.addons && course.addons.length > 0 && (
                      <div className="p-3 rounded-xl bg-slate-950/90 border border-indigo-500/30 space-y-2">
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
                          {course.addons.map((addon) => {
                            const isChecked = Boolean(courseAddonsSelected[addon.id]);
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

                    {/* Course Features */}
                    {course.features && course.features.length > 0 && (
                      <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-slate-300">
                        {course.features.map((feat) => (
                          <li key={feat.id} className="flex items-start gap-2">
                            <span className="text-amber-400 font-bold">✓</span>
                            <span>{feat.text}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {/* Sticky Price Card */}
                  <div className="lg:sticky lg:top-24 rounded-2xl bg-slate-950/95 border border-slate-800 p-4 space-y-3 text-center shadow-2xl flex flex-col justify-between">
                    <div>
                      <div className="text-[11px] uppercase font-extrabold tracking-wider text-slate-400">
                        Complete Pack Price
                      </div>

                      <div className="flex items-baseline justify-center gap-2 mt-2 flex-wrap">
                        <span className="text-3xl sm:text-4xl font-black text-amber-400">
                          {finalTotalPrice <= 0 ? 'Free' : `₹${finalTotalPrice.toLocaleString('en-IN')}`}
                        </span>
                        {rawOriginalPrice && (
                          <span className="text-lg text-slate-500 line-through">
                            ₹{rawOriginalPrice.toLocaleString('en-IN')}
                          </span>
                        )}
                      </div>

                      {youSave > 0 && (
                        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-xs font-bold mt-3">
                          <Check className="w-3.5 h-3.5" />
                          <span>You save ₹{youSave.toLocaleString('en-IN')}</span>
                        </div>
                      )}

                      <div className="mt-3 p-2.5 rounded-xl bg-slate-900 border border-slate-800/80 text-left space-y-2 text-xs text-slate-300">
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

                    <div className="space-y-2 pt-1">
                      <Link
                        href={`/courses/${course.slug}`}
                        onClick={(e) => {
                          if (previewMode) e.preventDefault();
                        }}
                        className="landing-btn btn-gold w-full text-center flex items-center justify-center gap-2 py-2.5"
                      >
                        <span>Enroll Now</span>
                        <ArrowRight className="w-4 h-4" />
                      </Link>

                      {settings.whatsapp_number && (
                        <a
                          href={waUrl}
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
                      )}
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
