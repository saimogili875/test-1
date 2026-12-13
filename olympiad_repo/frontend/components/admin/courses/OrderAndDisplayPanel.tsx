'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  GripVertical,
  Loader2,
  Save,
} from 'lucide-react';
import { apiClient, ApiError } from '@/lib/api-client';
import {
  DynamicClassPricingView,
  PricingCategoryData,
} from '@/components/landing/DynamicClassPricingView';

interface OrderingCourse {
  id: string;
  title: string;
  slug: string;
  price: string;
  original_price?: string | null;
  is_published: boolean;
  display_order: number;
  category: string | null;
}

interface OrderingCategory {
  id: string;
  name: string;
  slug: string;
  order: number;
  is_published: boolean;
  highlight_price?: string;
  published_courses_count: number;
  courses: OrderingCourse[];
}

interface OrderingOverviewResponse {
  categories: OrderingCategory[];
  uncategorized_courses: OrderingCourse[];
}

interface EmptyCategoryWarning {
  id: string;
  name: string;
  slug: string;
  position: number;
}

interface OrderAndDisplayPanelProps {
  onSuccess: (msg: string) => void;
  onError: (msg: string) => void;
}

function serializeOrderState(cats: OrderingCategory[]): string {
  return JSON.stringify(
    cats.map((c) => ({
      id: c.id,
      courses: c.courses.map((co) => co.id),
    })),
  );
}

export function OrderAndDisplayPanel({ onSuccess, onError }: OrderAndDisplayPanelProps) {
  // Keep latest onError in a ref so it is NOT a hook dependency. The parent passes an inline
  // arrow, so a new identity each render would re-trigger the load effect forever on error.
  const onErrorRef = useRef(onError);
  useEffect(() => {
    onErrorRef.current = onError;
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [categories, setCategories] = useState<OrderingCategory[]>([]);
  const [savedCategories, setSavedCategories] = useState<OrderingCategory[]>([]);
  const [uncategorized, setUncategorized] = useState<OrderingCourse[]>([]);
  const [selectedCatId, setSelectedCatId] = useState<string>('');

  const [dragCatId, setDragCatId] = useState<string | null>(null);
  const [dragCourseId, setDragCourseId] = useState<string | null>(null);
  const [catDrafts, setCatDrafts] = useState<Record<string, string>>({});
  const [courseDrafts, setCourseDrafts] = useState<Record<string, string>>({});

  const [confirmEmptyList, setConfirmEmptyList] = useState<EmptyCategoryWarning[] | null>(null);

  const syncDrafts = useCallback((cats: OrderingCategory[]) => {
    const nextCatDrafts: Record<string, string> = {};
    const nextCourseDrafts: Record<string, string> = {};
    cats.forEach((cat, cIdx) => {
      nextCatDrafts[cat.id] = String(cIdx + 1);
      cat.courses.forEach((co, coIdx) => {
        nextCourseDrafts[co.id] = String(coIdx + 1);
      });
    });
    setCatDrafts(nextCatDrafts);
    setCourseDrafts(nextCourseDrafts);
  }, []);

  const loadOrdering = useCallback(async () => {
    try {
      setLoading(true);
      const res = await apiClient.get<OrderingOverviewResponse>('/admin-panel/course-ordering/');
      const cats = res.categories || [];
      setCategories(cats);
      setSavedCategories(cats);
      setUncategorized(res.uncategorized_courses || []);
      syncDrafts(cats);
      setSelectedCatId((prev) => (cats.some((c) => c.id === prev) ? prev : cats[0]?.id || ''));
    } catch (err) {
      onErrorRef.current(err instanceof ApiError ? err.message : 'Failed to load course ordering.');
    } finally {
      setLoading(false);
    }
  }, [syncDrafts]);

  useEffect(() => {
    loadOrdering();
  }, [loadOrdering]);

  const hasUnsavedChanges = useMemo(
    () => serializeOrderState(categories) !== serializeOrderState(savedCategories),
    [categories, savedCategories],
  );

  useEffect(() => {
    if (!hasUnsavedChanges) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [hasUnsavedChanges]);

  const selectedCategory = useMemo(
    () => categories.find((c) => c.id === selectedCatId) || categories[0] || null,
    [categories, selectedCatId],
  );

  const moveCategoryLocally = (fromIdx: number, toIdx: number) => {
    if (toIdx < 0 || toIdx >= categories.length || fromIdx === toIdx) return;
    const next = [...categories];
    const [moved] = next.splice(fromIdx, 1);
    next.splice(toIdx, 0, moved);
    const renumbered = next.map((c, idx) => ({ ...c, order: idx + 1 }));
    setCategories(renumbered);
    syncDrafts(renumbered);
  };

  const moveCourseLocally = (catId: string, fromIdx: number, toIdx: number) => {
    setCategories((prev) => {
      const next = prev.map((cat) => {
        if (cat.id !== catId) return cat;
        if (toIdx < 0 || toIdx >= cat.courses.length || fromIdx === toIdx) return cat;
        const nextCourses = [...cat.courses];
        const [moved] = nextCourses.splice(fromIdx, 1);
        nextCourses.splice(toIdx, 0, moved);
        return {
          ...cat,
          courses: nextCourses.map((co, idx) => ({ ...co, display_order: idx + 1 })),
        };
      });
      syncDrafts(next);
      return next;
    });
  };

  const handleCatNumberMove = (catId: string, rawVal: string) => {
    const idx = categories.findIndex((c) => c.id === catId);
    if (idx === -1) return;
    const parsed = parseInt(rawVal, 10);
    if (Number.isNaN(parsed) || parsed < 1 || parsed > categories.length) {
      setCatDrafts((prev) => ({ ...prev, [catId]: String(idx + 1) }));
      return;
    }
    moveCategoryLocally(idx, parsed - 1);
  };

  const handleCourseNumberMove = (catId: string, courseId: string, rawVal: string) => {
    const cat = categories.find((c) => c.id === catId);
    if (!cat) return;
    const idx = cat.courses.findIndex((co) => co.id === courseId);
    if (idx === -1) return;
    const parsed = parseInt(rawVal, 10);
    if (Number.isNaN(parsed) || parsed < 1 || parsed > cat.courses.length) {
      setCourseDrafts((prev) => ({ ...prev, [courseId]: String(idx + 1) }));
      return;
    }
    moveCourseLocally(catId, idx, parsed - 1);
  };

  const getEmptyBeforeLast = (): EmptyCategoryWarning[] => {
    if (categories.length <= 1) return [];
    return categories
      .slice(0, -1)
      .map((cat, idx) => ({ cat, position: idx + 1 }))
      .filter(({ cat }) => cat.courses.filter((co) => co.is_published).length === 0)
      .map(({ cat, position }) => ({
        id: cat.id,
        name: cat.name,
        slug: cat.slug,
        position,
      }));
  };

  const commitSave = async (confirmEmpty: boolean) => {
    const snapshot = savedCategories;
    const coursesByCategory: Record<string, string[]> = {};
    categories.forEach((cat) => {
      coursesByCategory[cat.id] = cat.courses.map((co) => co.id);
    });

    try {
      setSaving(true);
      setConfirmEmptyList(null);
      const res = await apiClient.post<OrderingOverviewResponse>('/admin-panel/course-ordering/reorder/', {
        category_ids: categories.map((c) => c.id),
        courses_by_category: coursesByCategory,
        confirm_empty: confirmEmpty,
      });
      const updated = res.categories || [];
      setCategories(updated);
      setSavedCategories(updated);
      setUncategorized(res.uncategorized_courses || []);
      syncDrafts(updated);
      onSuccess('Class tabs and course order saved.');
    } catch (err) {
      // Optimistic UI rollback on error
      setCategories(snapshot);
      syncDrafts(snapshot);
      onError(err instanceof ApiError ? err.message : 'Failed to save order. Reverted changes.');
    } finally {
      setSaving(false);
    }
  };

  const handleSaveClick = () => {
    const emptyBeforeLast = getEmptyBeforeLast();
    if (emptyBeforeLast.length > 0) {
      setConfirmEmptyList(emptyBeforeLast);
      return;
    }
    commitSave(false);
  };

  const previewCategories: PricingCategoryData[] = useMemo(
    () =>
      categories.map((cat) => ({
        id: cat.id,
        slug: cat.slug,
        name: cat.name,
        highlight_price: cat.highlight_price,
        order: cat.order,
        is_published: cat.is_published,
        courses: cat.courses.map((co) => ({
          id: co.id,
          name: co.title,
          slug: co.slug,
          price: co.price,
          original_price: co.original_price,
          display_order: co.display_order,
          is_published: co.is_published,
          items: [],
          features: [],
        })),
      })),
    [categories],
  );

  if (loading) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-12 text-center text-slate-400">
        <Loader2 className="w-7 h-7 animate-spin mx-auto text-indigo-500 mb-3" />
        <p className="text-sm">Loading class &amp; course ordering...</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Top Save & Unsaved Changes Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex items-center gap-3 flex-wrap">
          <h2 className="text-base font-bold text-white">Order &amp; Display (1..n)</h2>
          {hasUnsavedChanges && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30">
              <AlertTriangle className="w-3.5 h-3.5" />
              Unsaved order changes
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={handleSaveClick}
          disabled={saving || !hasUnsavedChanges}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-50 transition-colors cursor-pointer"
        >
          {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
          <span>{saving ? 'Saving...' : 'Save order'}</span>
        </button>
      </div>

      {/* Warning for courses with no category */}
      {uncategorized.length > 0 && (
        <div className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-amber-300 font-bold text-sm">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>
              {uncategorized.length} {uncategorized.length === 1 ? 'course has' : 'courses have'} no class/category assigned
            </span>
          </div>
          <p className="text-xs text-amber-200/90 pl-6">
            Uncategorized courses will not appear under any student class tab:{' '}
            {uncategorized.map((c) => c.title).join(', ')}
          </p>
        </div>
      )}

      {/* Dual-List Editor */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left List: Categories (Classes) */}
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white">1. Classes / Categories</h3>
            <span className="text-xs text-slate-400">{categories.length} total</span>
          </div>

          <div className="space-y-2" role="list" aria-label="Classes order list">
            {categories.map((cat, idx) => {
              const isSelected = selectedCategory?.id === cat.id;
              const pubCount = cat.courses.filter((co) => co.is_published).length;
              return (
                <div
                  key={cat.id}
                  role="listitem"
                  draggable
                  onDragStart={() => setDragCatId(cat.id)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => {
                    if (!dragCatId || dragCatId === cat.id) return;
                    const fromIdx = categories.findIndex((c) => c.id === dragCatId);
                    if (fromIdx !== -1) moveCategoryLocally(fromIdx, idx);
                    setDragCatId(null);
                  }}
                  onDragEnd={() => setDragCatId(null)}
                  onClick={() => setSelectedCatId(cat.id)}
                  className={`flex items-center gap-2.5 p-3 rounded-xl border cursor-pointer transition-colors ${
                    isSelected
                      ? 'bg-indigo-950/40 border-indigo-500/70'
                      : 'bg-slate-950/70 border-slate-800 hover:border-slate-700'
                  }`}
                >
                  <GripVertical className="w-4 h-4 text-slate-500 cursor-grab shrink-0" />

                  <input
                    type="number"
                    min={1}
                    max={categories.length}
                    aria-label={`Position for class ${cat.name}`}
                    value={catDrafts[cat.id] ?? String(idx + 1)}
                    onClick={(e) => e.stopPropagation()}
                    onChange={(e) =>
                      setCatDrafts((prev) => ({ ...prev, [cat.id]: e.target.value }))
                    }
                    onBlur={(e) => handleCatNumberMove(cat.id, e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        handleCatNumberMove(cat.id, (e.target as HTMLInputElement).value);
                      }
                    }}
                    className="w-14 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs font-bold text-center text-white"
                  />

                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-xs font-bold text-white truncate">{cat.name}</span>
                      {pubCount === 0 && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/30">
                          no course yet
                        </span>
                      )}
                      {!cat.is_published && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-slate-800 text-slate-400">
                          hidden
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-slate-400">
                      {pubCount} published {pubCount === 1 ? 'course' : 'courses'}
                    </p>
                  </div>

                  <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      aria-label={`Move ${cat.name} up`}
                      disabled={idx === 0}
                      onClick={() => moveCategoryLocally(idx, idx - 1)}
                      className="p-1.5 rounded-lg border border-slate-800 text-slate-300 hover:text-white disabled:opacity-30"
                    >
                      <ArrowUp className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      aria-label={`Move ${cat.name} down`}
                      disabled={idx === categories.length - 1}
                      onClick={() => moveCategoryLocally(idx, idx + 1)}
                      className="p-1.5 rounded-lg border border-slate-800 text-slate-300 hover:text-white disabled:opacity-30"
                    >
                      <ArrowDown className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right List: Courses of selected category */}
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white">
              2. Courses in {selectedCategory ? selectedCategory.name : 'Selected Class'}
            </h3>
            <span className="text-xs text-slate-400">
              {selectedCategory ? selectedCategory.courses.length : 0} courses
            </span>
          </div>

          {!selectedCategory || selectedCategory.courses.length === 0 ? (
            <div className="py-10 text-center text-xs text-slate-400 border border-dashed border-slate-800 rounded-xl">
              No courses in this class yet. This tab stays hidden from students until it has a published course.
            </div>
          ) : (
            <div className="space-y-2" role="list" aria-label="Courses order list">
              {selectedCategory.courses.map((course, idx) => (
                <div
                  key={course.id}
                  role="listitem"
                  draggable
                  onDragStart={() => setDragCourseId(course.id)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => {
                    if (!dragCourseId || dragCourseId === course.id) return;
                    const fromIdx = selectedCategory.courses.findIndex((c) => c.id === dragCourseId);
                    if (fromIdx !== -1) moveCourseLocally(selectedCategory.id, fromIdx, idx);
                    setDragCourseId(null);
                  }}
                  onDragEnd={() => setDragCourseId(null)}
                  className="flex items-center gap-2.5 p-3 rounded-xl border border-slate-800 bg-slate-950/70"
                >
                  <GripVertical className="w-4 h-4 text-slate-500 cursor-grab shrink-0" />

                  <input
                    type="number"
                    min={1}
                    max={selectedCategory.courses.length}
                    aria-label={`Position for course ${course.title}`}
                    value={courseDrafts[course.id] ?? String(idx + 1)}
                    onChange={(e) =>
                      setCourseDrafts((prev) => ({ ...prev, [course.id]: e.target.value }))
                    }
                    onBlur={(e) =>
                      handleCourseNumberMove(selectedCategory.id, course.id, e.target.value)
                    }
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        handleCourseNumberMove(
                          selectedCategory.id,
                          course.id,
                          (e.target as HTMLInputElement).value,
                        );
                      }
                    }}
                    className="w-14 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs font-bold text-center text-white"
                  />

                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-bold text-white truncate">{course.title}</p>
                    <p className="text-[11px] text-slate-400">
                      ₹{Number(course.price || 0).toLocaleString('en-IN')}
                      {!course.is_published && (
                        <span className="ml-2 text-amber-300 font-semibold">• Draft</span>
                      )}
                    </p>
                  </div>

                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      aria-label={`Move ${course.title} up`}
                      disabled={idx === 0}
                      onClick={() => moveCourseLocally(selectedCategory.id, idx, idx - 1)}
                      className="p-1.5 rounded-lg border border-slate-800 text-slate-300 hover:text-white disabled:opacity-30"
                    >
                      <ArrowUp className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      aria-label={`Move ${course.title} down`}
                      disabled={idx === selectedCategory.courses.length - 1}
                      onClick={() => moveCourseLocally(selectedCategory.id, idx, idx + 1)}
                      className="p-1.5 rounded-lg border border-slate-800 text-slate-300 hover:text-white disabled:opacity-30"
                    >
                      <ArrowDown className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Live Student Preview */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-4">
        <div>
          <h3 className="text-sm font-bold text-white">Live Student Preview</h3>
          <p className="text-xs text-slate-400">
            Categories without a published course are automatically hidden from students.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-[#060B18] p-4 sm:p-6">
          {previewCategories.every((c) => c.courses.filter((co) => co.is_published !== false).length === 0) ? (
            <div className="py-10 text-center text-xs text-slate-400">
              No visible class tabs yet (at least one published category must have a published course).
            </div>
          ) : (
            <DynamicClassPricingView categories={previewCategories} previewMode />
          )}
        </div>
      </div>

      {/* 1..n-1 Empty Category Confirmation Modal */}
      {confirmEmptyList && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="max-w-md w-full rounded-2xl border border-slate-800 bg-slate-900 p-6 space-y-4 shadow-2xl">
            <div className="flex items-center gap-2 text-amber-300 font-bold text-base">
              <AlertTriangle className="w-5 h-5 shrink-0" />
              <span>Empty Categories in Positions 1..n-1</span>
            </div>
            <p className="text-xs text-slate-300 leading-relaxed">
              The following categories before the last position have no published courses. They will stay hidden from students until they have at least one published course:
            </p>
            <ul className="space-y-1 text-xs text-amber-200 list-disc pl-5">
              {confirmEmptyList.map((ec) => (
                <li key={ec.id}>
                  #{ec.position}: <strong>{ec.name}</strong>
                </li>
              ))}
            </ul>
            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setConfirmEmptyList(null)}
                className="px-4 py-2 rounded-xl text-xs font-semibold border border-slate-700 text-slate-300 hover:text-white"
              >
                Cancel &amp; Fix
              </button>
              <button
                type="button"
                onClick={() => commitSave(true)}
                className="px-4 py-2 rounded-xl text-xs font-bold bg-amber-400 text-slate-950 hover:bg-amber-300"
              >
                Save Order Anyway
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
