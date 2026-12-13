'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  GripVertical,
  Loader2,
  Plus,
  Save,
  Trash2,
} from 'lucide-react';
import { apiClient, ApiError } from '@/lib/api-client';
import {
  HomeCourseClassData,
  HomeCourseItemData,
  HomeCoursesSettingsData,
  HomeCoursesShowcase,
} from '@/components/landing/HomeCoursesShowcase';

interface AdminHomeCourseRow extends HomeCourseItemData {
  show_on_home: boolean;
  is_published: boolean;
  position: number | null;
}

interface AdminHomeClassRow {
  id: string;
  academic_class_id: string;
  name: string;
  slug: string;
  position: number;
  visible_course_count: number;
  courses: AdminHomeCourseRow[];
}

interface OverviewPayload {
  settings: HomeCoursesSettingsData;
  classes: AdminHomeClassRow[];
  available_classes: Array<{ id: string; name: string; slug: string; order: number }>;
  no_class_courses: Array<{ id: string; title: string; slug: string; is_published: boolean }>;
  warnings: {
    empty_classes: Array<{ home_class_id: string; class_name: string; position: number }>;
    unpublished_ticked_courses: Array<{ class_name: string; course_id: string; course_title: string }>;
  };
}

interface HomePageCoursesPanelProps {
  onSuccess: (msg: string) => void;
  onError: (msg: string) => void;
}

const DEFAULT_SETTINGS: HomeCoursesSettingsData = {
  badge: 'Interactive Class Curriculum Selector',
  heading: 'Select Your Class',
  description: '',
  whatsapp_number: '919382557693',
  whatsapp_message_template: 'Hi Ankit Sir, I want to enroll in {class_name} ({course_name}) for ₹{price}',
  is_enabled: true,
};

function stateSignature(settings: HomeCoursesSettingsData, classes: AdminHomeClassRow[]): string {
  return JSON.stringify({
    settings,
    classes: classes.map((c) => ({
      id: c.id,
      ticked: c.courses.filter((co) => co.show_on_home).map((co) => co.id),
    })),
  });
}

export function HomePageCoursesPanel({ onSuccess, onError }: HomePageCoursesPanelProps) {
  // Keep latest onError in a ref so it is NOT a hook dependency. The parent passes an inline
  // arrow, so a new identity each render would re-trigger the load effect forever on error.
  const onErrorRef = useRef(onError);
  useEffect(() => {
    onErrorRef.current = onError;
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [settings, setSettings] = useState<HomeCoursesSettingsData>(DEFAULT_SETTINGS);
  const [savedSettings, setSavedSettings] = useState<HomeCoursesSettingsData>(DEFAULT_SETTINGS);
  const [classes, setClasses] = useState<AdminHomeClassRow[]>([]);
  const [savedClasses, setSavedClasses] = useState<AdminHomeClassRow[]>([]);
  const [availableClasses, setAvailableClasses] = useState<Array<{ id: string; name: string; slug: string; order: number }>>([]);
  const [noClassCourses, setNoClassCourses] = useState<Array<{ id: string; title: string; slug: string }>>([]);

  const [selectedClassId, setSelectedClassId] = useState('');
  const [addClassId, setAddClassId] = useState('');
  const [dragId, setDragId] = useState<string | null>(null);
  const [draftPos, setDraftPos] = useState<Record<string, string>>({});

  const syncDrafts = useCallback((clsList: AdminHomeClassRow[]) => {
    const next: Record<string, string> = {};
    clsList.forEach((cls, idx) => {
      next[`cls:${cls.id}`] = String(idx + 1);
      const ticked = cls.courses.filter((co) => co.show_on_home);
      ticked.forEach((co, cIdx) => {
        next[`co:${cls.id}:${co.id}`] = String(cIdx + 1);
      });
    });
    setDraftPos(next);
  }, []);

  const applyOverview = useCallback(
    (res: OverviewPayload) => {
      setSettings(res.settings);
      setSavedSettings(res.settings);
      const clsList = res.classes || [];
      setClasses(clsList);
      setSavedClasses(clsList);
      syncDrafts(clsList);
      setAvailableClasses(res.available_classes || []);
      setAddClassId((prev) =>
        (res.available_classes || []).some((a) => a.id === prev) ? prev : res.available_classes?.[0]?.id || '',
      );
      setNoClassCourses(res.no_class_courses || []);
      setSelectedClassId((prev) => (clsList.some((c) => c.id === prev) ? prev : clsList[0]?.id || ''));
    },
    [syncDrafts],
  );

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      const res = await apiClient.get<OverviewPayload>('/admin-panel/home-courses/');
      applyOverview(res);
    } catch (err) {
      onErrorRef.current(err instanceof ApiError ? err.message : 'Failed to load Home Page Courses.');
    } finally {
      setLoading(false);
    }
  }, [applyOverview]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const hasUnsavedChanges = useMemo(
    () => stateSignature(settings, classes) !== stateSignature(savedSettings, savedClasses),
    [settings, classes, savedSettings, savedClasses],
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

  const activeClass = useMemo(
    () => classes.find((c) => c.id === selectedClassId) || classes[0] || null,
    [classes, selectedClassId],
  );

  const emptyClassesWarning = useMemo(
    () => classes.filter((cls) => cls.courses.filter((co) => co.show_on_home && co.is_published).length === 0),
    [classes],
  );

  const unpublishedTickedWarning = useMemo(() => {
    const list: Array<{ className: string; courseTitle: string }> = [];
    classes.forEach((cls) => {
      cls.courses.forEach((co) => {
        if (co.show_on_home && !co.is_published) {
          list.push({ className: cls.name, courseTitle: co.name });
        }
      });
    });
    return list;
  }, [classes]);

  const moveClassLocally = (fromIdx: number, toIdx: number) => {
    if (toIdx < 0 || toIdx >= classes.length || fromIdx === toIdx) return;
    const next = [...classes];
    const [moved] = next.splice(fromIdx, 1);
    next.splice(toIdx, 0, moved);
    const renumbered = next.map((c, idx) => ({ ...c, position: idx + 1 }));
    setClasses(renumbered);
    syncDrafts(renumbered);
  };

  const moveTickedCourseLocally = (homeClassId: string, fromIdx: number, toIdx: number) => {
    setClasses((prev) => {
      const next = prev.map((cls) => {
        if (cls.id !== homeClassId) return cls;
        const ticked = cls.courses.filter((co) => co.show_on_home);
        const unticked = cls.courses.filter((co) => !co.show_on_home);
        if (toIdx < 0 || toIdx >= ticked.length || fromIdx === toIdx) return cls;
        const [moved] = ticked.splice(fromIdx, 1);
        ticked.splice(toIdx, 0, moved);
        const renumberedTicked = ticked.map((co, idx) => ({ ...co, position: idx + 1 }));
        return { ...cls, courses: [...renumberedTicked, ...unticked] };
      });
      syncDrafts(next);
      return next;
    });
  };

  const handleAddClass = async () => {
    if (!addClassId) return;
    try {
      const res = await apiClient.post<OverviewPayload>('/admin-panel/home-courses/classes/add/', {
        academic_class_id: addClassId,
      });
      applyOverview(res);
      onSuccess('Class tab added to Home Page Courses.');
    } catch (err) {
      onError(err instanceof ApiError ? err.message : 'Failed to add class.');
    }
  };

  const handleRemoveClass = async (homeClassId: string) => {
    try {
      const res = await apiClient.delete<OverviewPayload>(
        `/admin-panel/home-courses/classes/${homeClassId}/`,
      );
      applyOverview(res);
      onSuccess('Class removed from Home Page Courses.');
    } catch (err) {
      onError(err instanceof ApiError ? err.message : 'Failed to remove class.');
    }
  };

  const handleToggleCourse = async (homeClassId: string, courseId: string, nextTicked: boolean) => {
    try {
      const res = await apiClient.post<OverviewPayload>('/admin-panel/home-courses/courses/toggle/', {
        home_class_id: homeClassId,
        course_id: courseId,
        show_on_home: nextTicked,
      });
      applyOverview(res);
    } catch (err) {
      onError(err instanceof ApiError ? err.message : 'Failed to toggle course.');
    }
  };

  const handleSaveAll = async () => {
    const snapshotSettings = savedSettings;
    const snapshotClasses = savedClasses;
    try {
      setSaving(true);
      await apiClient.put('/admin-panel/home-courses/settings/', settings);

      if (classes.length > 0) {
        await apiClient.post('/admin-panel/home-courses/classes/reorder/', {
          ordered_ids: classes.map((c) => c.id),
        });
      }

      const courseReorderCalls = classes
        .map((cls) => ({
          clsId: cls.id,
          tickedIds: cls.courses.filter((co) => co.show_on_home).map((co) => co.id),
        }))
        .filter((x) => x.tickedIds.length > 0)
        .map((x) =>
          apiClient.post('/admin-panel/home-courses/courses/reorder/', {
            home_class_id: x.clsId,
            ordered_course_ids: x.tickedIds,
          }),
        );

      if (courseReorderCalls.length > 0) {
        await Promise.all(courseReorderCalls);
      }

      const fresh = await apiClient.get<OverviewPayload>('/admin-panel/home-courses/');
      applyOverview(fresh);
      onSuccess('Home Page Courses saved and cache cleared.');
    } catch (err) {
      setSettings(snapshotSettings);
      setClasses(snapshotClasses);
      syncDrafts(snapshotClasses);
      onError(err instanceof ApiError ? err.message : 'Failed to save Home Page Courses. Reverted changes.');
    } finally {
      setSaving(false);
    }
  };

  const previewClasses: HomeCourseClassData[] = useMemo(
    () =>
      classes.map((cls) => ({
        id: cls.id,
        academic_class_id: cls.academic_class_id,
        name: cls.name,
        slug: cls.slug,
        position: cls.position,
        courses: cls.courses.filter((co) => co.show_on_home && co.is_published),
      })),
    [classes],
  );

  if (loading) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-12 text-center text-slate-400">
        <Loader2 className="w-7 h-7 animate-spin mx-auto text-indigo-500 mb-2" />
        <p className="text-sm">Loading Home Page Courses...</p>
      </div>
    );
  }

  const tickedCourses = activeClass ? activeClass.courses.filter((c) => c.show_on_home) : [];
  const untickedCourses = activeClass ? activeClass.courses.filter((c) => !c.show_on_home) : [];

  return (
    <div className="space-y-6">
      {/* Top Save & Toggle Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex items-center gap-3 flex-wrap">
          <label className="flex items-center gap-2 text-xs font-bold text-white cursor-pointer">
            <input
              type="checkbox"
              checked={settings.is_enabled}
              onChange={(e) => setSettings((p) => ({ ...p, is_enabled: e.target.checked }))}
              className="w-4 h-4 accent-amber-400"
            />
            <span>Show &quot;Select Your Class&quot; Section on Home Page</span>
          </label>
          {hasUnsavedChanges && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30">
              <AlertTriangle className="w-3.5 h-3.5" />
              Unsaved changes
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={handleSaveAll}
          disabled={saving}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-50 cursor-pointer"
        >
          {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
          <span>{saving ? 'Saving...' : 'Save order & settings'}</span>
        </button>
      </div>

      {/* Pre-save Warnings */}
      {(emptyClassesWarning.length > 0 || unpublishedTickedWarning.length > 0 || noClassCourses.length > 0) && (
        <div className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 space-y-2 text-xs text-amber-200">
          {emptyClassesWarning.length > 0 && (
            <div>
              <strong className="text-amber-300">Classes with no ticked published course (hidden from students):</strong>{' '}
              {emptyClassesWarning.map((c) => c.name).join(', ')}
            </div>
          )}
          {unpublishedTickedWarning.length > 0 && (
            <div>
              <strong className="text-amber-300">Ticked courses that are unpublished (hidden automatically):</strong>{' '}
              {unpublishedTickedWarning.map((w) => `${w.courseTitle} (${w.className})`).join(', ')}
            </div>
          )}
          {noClassCourses.length > 0 && (
            <div>
              <strong className="text-amber-300">Published courses with no class assigned:</strong>{' '}
              {noClassCourses.map((c) => c.title).join(', ')}
            </div>
          )}
        </div>
      )}

      {/* Section Texts & WhatsApp Settings */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        <div>
          <label className="block text-xs font-semibold text-slate-300 mb-1">Badge Text</label>
          <input
            type="text"
            value={settings.badge}
            onChange={(e) => setSettings((p) => ({ ...p, badge: e.target.value }))}
            className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
          />
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-300 mb-1">Heading</label>
          <input
            type="text"
            value={settings.heading}
            onChange={(e) => setSettings((p) => ({ ...p, heading: e.target.value }))}
            className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
          />
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-300 mb-1">WhatsApp Number</label>
          <input
            type="text"
            value={settings.whatsapp_number}
            onChange={(e) => setSettings((p) => ({ ...p, whatsapp_number: e.target.value }))}
            className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
          />
        </div>
        <div className="sm:col-span-2">
          <label className="block text-xs font-semibold text-slate-300 mb-1">Description</label>
          <input
            type="text"
            value={settings.description}
            onChange={(e) => setSettings((p) => ({ ...p, description: e.target.value }))}
            className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
          />
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-300 mb-1">WhatsApp Message Template</label>
          <input
            type="text"
            value={settings.whatsapp_message_template}
            onChange={(e) => setSettings((p) => ({ ...p, whatsapp_message_template: e.target.value }))}
            className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
          />
        </div>
      </div>

      {/* Dual Lists: Classes (Left) & Linked Courses (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white">1. Class Tabs (1..n)</h3>
            <span className="text-xs text-slate-400">{classes.length} classes</span>
          </div>

          <div className="flex items-center gap-2">
            <select
              value={addClassId}
              onChange={(e) => setAddClassId(e.target.value)}
              disabled={availableClasses.length === 0}
              className="flex-1 px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
            >
              {availableClasses.length === 0 ? (
                <option value="">All classes added</option>
              ) : (
                availableClasses.map((ac) => (
                  <option key={ac.id} value={ac.id}>
                    {ac.name}
                  </option>
                ))
              )}
            </select>
            <button
              type="button"
              onClick={handleAddClass}
              disabled={!addClassId}
              className="inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs font-bold bg-amber-400 text-slate-950 disabled:opacity-40 cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" /> Add
            </button>
          </div>

          <div className="space-y-2">
            {classes.map((cls, idx) => (
              <div
                key={cls.id}
                draggable
                onDragStart={() => setDragId(`cls:${cls.id}`)}
                onDragOver={(e) => e.preventDefault()}
                onDrop={() => {
                  if (!dragId || !dragId.startsWith('cls:')) return;
                  const srcId = dragId.slice(4);
                  const fromIdx = classes.findIndex((c) => c.id === srcId);
                  if (fromIdx !== -1) moveClassLocally(fromIdx, idx);
                  setDragId(null);
                }}
                onClick={() => setSelectedClassId(cls.id)}
                className={`flex items-center gap-2 p-3 rounded-xl border cursor-pointer ${
                  activeClass?.id === cls.id
                    ? 'bg-indigo-950/40 border-indigo-500/70'
                    : 'bg-slate-950/70 border-slate-800'
                }`}
              >
                <GripVertical className="w-4 h-4 text-slate-500 cursor-grab shrink-0" />
                <input
                  type="number"
                  min={1}
                  max={classes.length}
                  aria-label={`Position for class ${cls.name}`}
                  value={draftPos[`cls:${cls.id}`] ?? String(idx + 1)}
                  onClick={(e) => e.stopPropagation()}
                  onChange={(e) => setDraftPos((p) => ({ ...p, [`cls:${cls.id}`]: e.target.value }))}
                  onBlur={(e) => {
                    const p = parseInt(e.target.value, 10);
                    if (!Number.isNaN(p) && p >= 1 && p <= classes.length) moveClassLocally(idx, p - 1);
                    else setDraftPos((prev) => ({ ...prev, [`cls:${cls.id}`]: String(idx + 1) }));
                  }}
                  className="w-12 px-1.5 py-1 rounded bg-slate-900 border border-slate-700 text-xs font-bold text-center text-white"
                />
                <div className="flex-1 min-w-0">
                  <p className="text-xs font-bold text-white truncate">{cls.name}</p>
                  <p className="text-[11px] text-slate-400">
                    {cls.courses.filter((co) => co.show_on_home && co.is_published).length} visible on home
                  </p>
                </div>
                <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
                  <button
                    type="button"
                    aria-label={`Move ${cls.name} up`}
                    disabled={idx === 0}
                    onClick={() => moveClassLocally(idx, idx - 1)}
                    className="p-1 rounded border border-slate-800 text-slate-300 disabled:opacity-30"
                  >
                    <ArrowUp className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Move ${cls.name} down`}
                    disabled={idx === classes.length - 1}
                    onClick={() => moveClassLocally(idx, idx + 1)}
                    className="p-1 rounded border border-slate-800 text-slate-300 disabled:opacity-30"
                  >
                    <ArrowDown className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Remove ${cls.name}`}
                    onClick={() => handleRemoveClass(cls.id)}
                    className="p-1 rounded border border-rose-500/30 text-rose-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white">
              2. Courses in {activeClass ? activeClass.name : 'Selected Class'}
            </h3>
            <span className="text-xs text-slate-400">{tickedCourses.length} shown on home</span>
          </div>

          {!activeClass ? (
            <p className="text-xs text-slate-400 py-8 text-center">Select or add a class tab on the left.</p>
          ) : activeClass.courses.length === 0 ? (
            <p className="text-xs text-slate-400 py-8 text-center">
              No courses are linked to {activeClass.name} yet.
            </p>
          ) : (
            <div className="space-y-2">
              {tickedCourses.map((co, idx) => (
                <div
                  key={co.id}
                  draggable
                  onDragStart={() => setDragId(`co:${co.id}`)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => {
                    if (!dragId || !dragId.startsWith('co:')) return;
                    const srcId = dragId.slice(3);
                    const fromIdx = tickedCourses.findIndex((x) => x.id === srcId);
                    if (fromIdx !== -1) moveTickedCourseLocally(activeClass.id, fromIdx, idx);
                    setDragId(null);
                  }}
                  className="flex items-center gap-2 p-3 rounded-xl border border-slate-800 bg-slate-950/70"
                >
                  <GripVertical className="w-4 h-4 text-slate-500 cursor-grab shrink-0" />
                  <input
                    type="number"
                    min={1}
                    max={tickedCourses.length}
                    aria-label={`Position for ${co.name}`}
                    value={draftPos[`co:${activeClass.id}:${co.id}`] ?? String(idx + 1)}
                    onChange={(e) =>
                      setDraftPos((p) => ({ ...p, [`co:${activeClass.id}:${co.id}`]: e.target.value }))
                    }
                    onBlur={(e) => {
                      const p = parseInt(e.target.value, 10);
                      if (!Number.isNaN(p) && p >= 1 && p <= tickedCourses.length) {
                        moveTickedCourseLocally(activeClass.id, idx, p - 1);
                      } else {
                        setDraftPos((prev) => ({
                          ...prev,
                          [`co:${activeClass.id}:${co.id}`]: String(idx + 1),
                        }));
                      }
                    }}
                    className="w-12 px-1.5 py-1 rounded bg-slate-900 border border-slate-700 text-xs font-bold text-center text-white"
                  />
                  <label className="flex items-center gap-2 flex-1 min-w-0 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={true}
                      onChange={() => handleToggleCourse(activeClass.id, co.id, false)}
                      className="w-4 h-4 accent-amber-400 shrink-0"
                    />
                    <span className="text-xs font-bold text-white truncate">{co.name}</span>
                    {!co.is_published && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300">
                        Draft
                      </span>
                    )}
                  </label>
                  <button
                    type="button"
                    aria-label={`Move ${co.name} up`}
                    disabled={idx === 0}
                    onClick={() => moveTickedCourseLocally(activeClass.id, idx, idx - 1)}
                    className="p-1 rounded border border-slate-800 text-slate-300 disabled:opacity-30"
                  >
                    <ArrowUp className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Move ${co.name} down`}
                    disabled={idx === tickedCourses.length - 1}
                    onClick={() => moveTickedCourseLocally(activeClass.id, idx, idx + 1)}
                    className="p-1 rounded border border-slate-800 text-slate-300 disabled:opacity-30"
                  >
                    <ArrowDown className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}

              {untickedCourses.map((co) => (
                <label
                  key={co.id}
                  className="flex items-center gap-2.5 p-3 rounded-xl border border-dashed border-slate-800 bg-slate-950/30 cursor-pointer"
                >
                  <input
                    type="checkbox"
                    checked={false}
                    onChange={() => handleToggleCourse(activeClass.id, co.id, true)}
                    className="w-4 h-4 accent-amber-400"
                  />
                  <span className="text-xs text-slate-300 truncate">{co.name}</span>
                  <span className="text-[10px] text-slate-500 ml-auto">Show on home</span>
                </label>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Live Preview */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-3">
        <h3 className="text-sm font-bold text-white">Live Student Preview</h3>
        <div className="rounded-2xl border border-slate-800 bg-[#060B18] p-4 sm:p-6">
          {!settings.is_enabled || previewClasses.every((c) => c.courses.length === 0) ? (
            <p className="text-center text-xs text-slate-400 py-8">
              Section is hidden from students (disabled or no visible courses).
            </p>
          ) : (
            <HomeCoursesShowcase settings={settings} classes={previewClasses} previewMode />
          )}
        </div>
      </div>
    </div>
  );
}
