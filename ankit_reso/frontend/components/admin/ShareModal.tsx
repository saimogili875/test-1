'use client';

import React, { useState, useEffect } from 'react';
import { apiClient } from '@/lib/api-client';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import {
  X,
  Share2,
  Copy,
  Link as LinkIcon,
  CheckSquare,
  Square,
  ChevronDown,
  ChevronRight,
  Loader2,
  AlertCircle,
  CheckCircle2,
  FileText,
  Video,
  Award,
} from 'lucide-react';

interface PreviewItem {
  id: string;
  title: string;
  order: number;
  is_published: boolean;
  is_free_preview: boolean;
  has_pdf: boolean;
  has_solution: boolean;
  has_video: boolean;
  video_title?: string | null;
  has_exam: boolean;
  exam_title?: string | null;
  source_item_id?: string | null;
  subject_name?: string | null;
  chapter_name?: string | null;
}

interface PreviewSection {
  id: string;
  title: string;
  section_type: string;
  order: number;
  items_count: number;
  items: PreviewItem[];
}

interface PreviewTestSeries {
  id: string;
  title: string;
  price: string;
  tests_count: number;
  tests: Array<{
    id: string;
    title: string;
    test_type: string;
    duration_minutes: number;
    total_marks: number;
  }>;
}

export interface ShareModalProps {
  isOpen: boolean;
  onClose: () => void;
  sourceCourse: { id: string; title: string };
  courses: Array<{ id: string; title: string }>;
  onSuccess?: () => void;
}

export function ShareModal({
  isOpen,
  onClose,
  sourceCourse,
  courses,
  onSuccess,
}: ShareModalProps) {
  const [targetCourseIds, setTargetCourseIds] = useState<string[]>([]);
  const [mode, setMode] = useState<'link' | 'copy'>('link');
  const [courseFilter, setCourseFilter] = useState('');

  const [isLoadingPreview, setIsLoadingPreview] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [sections, setSections] = useState<PreviewSection[]>([]);
  const [testSeries, setTestSeries] = useState<PreviewTestSeries[]>([]);

  const [selectedItemIds, setSelectedItemIds] = useState<Set<string>>(new Set());
  const [selectedSeriesIds, setSelectedSeriesIds] = useState<Set<string>>(new Set());
  const [expandedSections, setExpandedSections] = useState<Set<string>>(new Set());

  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  // Eligible target courses (exclude source)
  const eligibleCourses = courses.filter(
    (c) => c.id !== sourceCourse.id && c.title.toLowerCase().includes(courseFilter.toLowerCase())
  );

  useEffect(() => {
    if (!isOpen || !sourceCourse.id) return;
    setIsLoadingPreview(true);
    setFeedback(null);
    setSelectedItemIds(new Set());
    setSelectedSeriesIds(new Set());
    setTargetCourseIds([]);

    apiClient
      .get<{
        course: { id: string; title: string };
        sections: PreviewSection[];
        test_series: PreviewTestSeries[];
      }>(`/api/course-content/admin/share-preview/?course=${sourceCourse.id}`)
      .then((res) => {
        setSections(res.sections || []);
        setTestSeries(res.test_series || []);
        // Expand all sections by default
        setExpandedSections(new Set((res.sections || []).map((s) => s.id)));
      })
      .catch((err: unknown) => {
        const msg = err instanceof Error ? err.message : 'Failed to load course preview content.';
        setFeedback({ type: 'error', message: msg });
      })
      .finally(() => {
        setIsLoadingPreview(false);
      });
  }, [isOpen, sourceCourse.id]);

  if (!isOpen) return null;

  // Toggle single item selection
  const toggleItem = (itemId: string) => {
    const next = new Set(selectedItemIds);
    if (next.has(itemId)) {
      next.delete(itemId);
    } else {
      next.add(itemId);
    }
    setSelectedItemIds(next);
  };

  // Toggle all items in a section
  const toggleSection = (section: PreviewSection) => {
    const sectionItemIds = section.items.map((it) => it.id);
    const allSelected = sectionItemIds.every((id) => selectedItemIds.has(id));
    const next = new Set(selectedItemIds);

    if (allSelected) {
      sectionItemIds.forEach((id) => next.delete(id));
    } else {
      sectionItemIds.forEach((id) => next.add(id));
    }
    setSelectedItemIds(next);
  };

  // Toggle series
  const toggleSeries = (seriesId: string) => {
    const next = new Set(selectedSeriesIds);
    if (next.has(seriesId)) {
      next.delete(seriesId);
    } else {
      next.add(seriesId);
    }
    setSelectedSeriesIds(next);
  };

  // Select all content across entire course
  const toggleSelectAll = () => {
    const allItemIds = sections.flatMap((s) => s.items.map((it) => it.id));
    const allSeriesIds = testSeries.map((ts) => ts.id);
    const areAllSelected =
      allItemIds.every((id) => selectedItemIds.has(id)) &&
      allSeriesIds.every((id) => selectedSeriesIds.has(id));

    if (areAllSelected) {
      setSelectedItemIds(new Set());
      setSelectedSeriesIds(new Set());
    } else {
      setSelectedItemIds(new Set(allItemIds));
      setSelectedSeriesIds(new Set(allSeriesIds));
    }
  };

  // Toggle target course selection
  const toggleTargetCourse = (courseId: string) => {
    setTargetCourseIds((prev) =>
      prev.includes(courseId) ? prev.filter((id) => id !== courseId) : [...prev, courseId]
    );
  };

  const handleShare = async () => {
    if (targetCourseIds.length === 0) {
      setFeedback({ type: 'error', message: 'Please select at least one target course.' });
      return;
    }
    if (selectedItemIds.size === 0 && selectedSeriesIds.size === 0) {
      setFeedback({ type: 'error', message: 'Please select at least one item or series to share.' });
      return;
    }

    setIsSubmitting(true);
    setFeedback(null);

    try {
      const res = await apiClient.post<{
        message: string;
        total_created: number;
        total_skipped: number;
        courses: Array<{ course_id: string; course_title: string; created: number; skipped: number }>;
      }>('/api/course-content/admin/share/', {
        source_course: sourceCourse.id,
        target_courses: targetCourseIds,
        mode,
        item_ids: Array.from(selectedItemIds),
        series_ids: Array.from(selectedSeriesIds),
      });

      setFeedback({
        type: 'success',
        message: `${res.message} (${res.total_created} items created, ${res.total_skipped} skipped).`,
      });

      if (onSuccess) {
        setTimeout(() => {
          onSuccess();
          onClose();
        }, 1200);
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Sharing failed. Please check parameters.';
      setFeedback({ type: 'error', message: msg });
    } finally {
      setIsSubmitting(false);
    }
  };

  const totalItemsCount = sections.reduce((acc, s) => acc + s.items.length, 0);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm animate-in fade-in duration-200 overflow-y-auto">
      <div className="bg-slate-900 border border-slate-800 rounded-xl max-w-3xl w-full p-6 shadow-2xl space-y-5 my-8 max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-800 pb-3 shrink-0">
          <div className="flex items-center gap-2">
            <Share2 className="w-5 h-5 text-amber-400" />
            <div>
              <h3 className="font-semibold text-slate-100 text-lg">Share Course Content</h3>
              <p className="text-xs text-slate-400">
                Source: <span className="text-amber-300 font-medium">{sourceCourse.title}</span>
              </p>
            </div>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-200">
            <X className="w-5 h-5" />
          </button>
        </div>

        {feedback && (
          <div
            className={`p-3 rounded-lg flex items-center gap-2 text-xs shrink-0 ${
              feedback.type === 'success'
                ? 'bg-emerald-950/40 border border-emerald-500/30 text-emerald-300'
                : 'bg-rose-950/40 border border-rose-500/30 text-rose-300'
            }`}
          >
            {feedback.type === 'success' ? (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            ) : (
              <AlertCircle className="w-4 h-4 shrink-0" />
            )}
            <span>{feedback.message}</span>
          </div>
        )}

        <div className="space-y-4 overflow-y-auto pr-1 flex-1">
          {/* STEP 1: Target Courses */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-slate-200 uppercase tracking-wider">
                1. Select Target Course(s) *
              </label>
              <span className="text-[11px] text-amber-400 font-medium">
                {targetCourseIds.length} course{targetCourseIds.length !== 1 ? 's' : ''} selected
              </span>
            </div>

            <input
              type="text"
              placeholder="Search target courses..."
              value={courseFilter}
              onChange={(e) => setCourseFilter(e.target.value)}
              className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-amber-500"
            />

            <div className="max-h-36 overflow-y-auto bg-slate-950/60 border border-slate-800 rounded-lg p-2 space-y-1">
              {eligibleCourses.length === 0 ? (
                <p className="text-xs text-slate-500 py-2 text-center">No other courses available.</p>
              ) : (
                eligibleCourses.map((c) => {
                  const isSelected = targetCourseIds.includes(c.id);
                  return (
                    <label
                      key={c.id}
                      className={`flex items-center gap-2.5 p-2 rounded-md cursor-pointer transition-all text-xs ${
                        isSelected
                          ? 'bg-amber-950/30 border border-amber-500/40 text-amber-200'
                          : 'hover:bg-slate-900 text-slate-300'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={isSelected}
                        onChange={() => toggleTargetCourse(c.id)}
                        className="rounded bg-slate-900 border-slate-700 text-amber-500 focus:ring-amber-500/20"
                      />
                      <span className="truncate">{c.title}</span>
                    </label>
                  );
                })
              )}
            </div>
          </div>

          {/* STEP 2: Mode Selection */}
          <div className="space-y-2 pt-1">
            <label className="text-xs font-semibold text-slate-200 uppercase tracking-wider block">
              2. Choose Sharing Mode
            </label>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div
                onClick={() => setMode('link')}
                className={`p-3.5 rounded-lg border cursor-pointer transition-all space-y-1 ${
                  mode === 'link'
                    ? 'border-amber-500 bg-amber-950/20 text-slate-100'
                    : 'border-slate-800 bg-slate-950/60 hover:border-slate-700 text-slate-400'
                }`}
              >
                <div className="flex items-center gap-2 font-medium text-xs text-slate-200">
                  <LinkIcon className="w-4 h-4 text-amber-400" />
                  <span>Link (By Reference)</span>
                  <Badge variant="outline" className="text-[10px] py-0 px-1 border-amber-500/30 text-amber-300">
                    Recommended
                  </Badge>
                </div>
                <p className="text-[11px] text-slate-400">
                  Reuses exact same Videos, PDF Assets, and Tests. Any edits sync everywhere automatically.
                </p>
              </div>

              <div
                onClick={() => setMode('copy')}
                className={`p-3.5 rounded-lg border cursor-pointer transition-all space-y-1 ${
                  mode === 'copy'
                    ? 'border-purple-500 bg-purple-950/20 text-slate-100'
                    : 'border-slate-800 bg-slate-950/60 hover:border-slate-700 text-slate-400'
                }`}
              >
                <div className="flex items-center gap-2 font-medium text-xs text-slate-200">
                  <Copy className="w-4 h-4 text-purple-400" />
                  <span>Independent Copy</span>
                </div>
                <p className="text-[11px] text-slate-400">
                  Deep-clones CBT tests and duplicates Asset records (referencing same R2 storage key).
                </p>
              </div>
            </div>
          </div>

          {/* STEP 3: Content Selection Tree */}
          <div className="space-y-2 pt-1">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-slate-200 uppercase tracking-wider">
                3. Select Content to Share ({selectedItemIds.size + selectedSeriesIds.size} selected)
              </label>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={toggleSelectAll}
                className="text-xs text-amber-400 hover:text-amber-300 h-7 px-2"
              >
                {selectedItemIds.size === totalItemsCount ? 'Deselect All' : 'Select All Content'}
              </Button>
            </div>

            {isLoadingPreview ? (
              <div className="flex items-center justify-center py-8 text-xs text-slate-400">
                <Loader2 className="w-4 h-4 animate-spin mr-2 text-amber-400" />
                Loading course content tree...
              </div>
            ) : sections.length === 0 && testSeries.length === 0 ? (
              <p className="text-xs text-slate-500 py-6 text-center border border-slate-800 rounded-lg">
                No content items found in this course to share.
              </p>
            ) : (
              <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                {sections.map((section) => {
                  const isExpanded = expandedSections.has(section.id);
                  const allSectionSelected =
                    section.items.length > 0 &&
                    section.items.every((it) => selectedItemIds.has(it.id));
                  const someSectionSelected =
                    section.items.some((it) => selectedItemIds.has(it.id)) && !allSectionSelected;

                  return (
                    <div
                      key={section.id}
                      className="border border-slate-800 bg-slate-950/70 rounded-lg overflow-hidden"
                    >
                      {/* Section header */}
                      <div className="flex items-center justify-between p-2.5 bg-slate-900/60">
                        <div className="flex items-center gap-2 min-w-0">
                          <button
                            type="button"
                            onClick={() => toggleSection(section)}
                            className="text-slate-400 hover:text-amber-400"
                          >
                            {allSectionSelected ? (
                              <CheckSquare className="w-4 h-4 text-amber-400" />
                            ) : someSectionSelected ? (
                              <CheckSquare className="w-4 h-4 text-amber-500/60" />
                            ) : (
                              <Square className="w-4 h-4 text-slate-600" />
                            )}
                          </button>
                          <span className="text-xs font-semibold text-slate-200 truncate">
                            {section.title}
                          </span>
                          <span className="text-[10px] text-slate-400">
                            ({section.items.length} items)
                          </span>
                        </div>

                        <button
                          type="button"
                          onClick={() => {
                            const next = new Set(expandedSections);
                            if (next.has(section.id)) next.delete(section.id);
                            else next.add(section.id);
                            setExpandedSections(next);
                          }}
                          className="text-slate-400 hover:text-slate-200 p-1"
                        >
                          {isExpanded ? (
                            <ChevronDown className="w-3.5 h-3.5" />
                          ) : (
                            <ChevronRight className="w-3.5 h-3.5" />
                          )}
                        </button>
                      </div>

                      {/* Items */}
                      {isExpanded && (
                        <div className="divide-y divide-slate-800/60 px-3 py-1 bg-slate-950/40">
                          {section.items.length === 0 ? (
                            <p className="text-[11px] text-slate-500 py-1.5">No items in this section.</p>
                          ) : (
                            section.items.map((it) => {
                              const isChecked = selectedItemIds.has(it.id);
                              return (
                                <label
                                  key={it.id}
                                  className="flex items-center justify-between py-1.5 cursor-pointer text-xs hover:text-slate-100"
                                >
                                  <div className="flex items-center gap-2 min-w-0">
                                    <input
                                      type="checkbox"
                                      checked={isChecked}
                                      onChange={() => toggleItem(it.id)}
                                      className="rounded bg-slate-900 border-slate-700 text-amber-500 focus:ring-amber-500/20"
                                    />
                                    <span className="truncate text-slate-300">{it.title}</span>
                                  </div>
                                  <div className="flex items-center gap-1.5 shrink-0 ml-2">
                                    {it.has_pdf && (
                                      <span title="PDF Document">
                                        <FileText className="w-3.5 h-3.5 text-amber-400" />
                                      </span>
                                    )}
                                    {it.has_video && (
                                      <span title="Video">
                                        <Video className="w-3.5 h-3.5 text-red-400" />
                                      </span>
                                    )}
                                    {it.has_exam && (
                                      <span title="CBT Exam">
                                        <Award className="w-3.5 h-3.5 text-purple-400" />
                                      </span>
                                    )}
                                  </div>
                                </label>
                              );
                            })
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}

                {/* Test Series */}
                {testSeries.length > 0 && (
                  <div className="border border-purple-500/20 bg-purple-950/10 rounded-lg p-2.5 space-y-1.5">
                    <p className="text-xs font-semibold text-purple-300">Test Series Bundles</p>
                    <div className="space-y-1">
                      {testSeries.map((ts) => {
                        const isChecked = selectedSeriesIds.has(ts.id);
                        return (
                          <label
                            key={ts.id}
                            className="flex items-center justify-between py-1 px-1.5 rounded cursor-pointer text-xs hover:bg-purple-950/30"
                          >
                            <div className="flex items-center gap-2 min-w-0">
                              <input
                                type="checkbox"
                                checked={isChecked}
                                onChange={() => toggleSeries(ts.id)}
                                className="rounded bg-slate-900 border-purple-500/40 text-purple-500 focus:ring-purple-500/20"
                              />
                              <span className="truncate text-slate-200">{ts.title}</span>
                            </div>
                            <span className="text-[11px] text-purple-400 shrink-0">
                              {ts.tests_count} test{ts.tests_count !== 1 ? 's' : ''}
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between pt-3 border-t border-slate-800 shrink-0">
          <Button type="button" variant="ghost" onClick={onClose} className="text-slate-400 text-xs">
            Cancel
          </Button>

          <Button
            type="button"
            onClick={handleShare}
            disabled={isSubmitting || targetCourseIds.length === 0 || (selectedItemIds.size === 0 && selectedSeriesIds.size === 0)}
            className="bg-amber-600 hover:bg-amber-500 text-slate-950 font-medium text-xs h-9 px-4"
          >
            {isSubmitting ? (
              <Loader2 className="w-4 h-4 animate-spin mr-1.5" />
            ) : (
              <Share2 className="w-4 h-4 mr-1.5" />
            )}
            Share to {targetCourseIds.length} Course{targetCourseIds.length !== 1 ? 's' : ''}
          </Button>
        </div>
      </div>
    </div>
  );
}
