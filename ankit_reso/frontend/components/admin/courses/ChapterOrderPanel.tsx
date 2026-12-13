'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronRight,
  Download,
  GripVertical,
  Loader2,
  RotateCcw,
  Save,
  Sparkles,
} from 'lucide-react';
import { apiClient, ApiError, buildApiUrl } from '@/lib/api-client';

type ContentKind = 'LECTURES' | 'MODULES' | 'SHORT_NOTES' | 'DPP';

interface OrderItemRow {
  id: string;
  title: string;
  order: number;
  is_published: boolean;
}

interface ChapterOrderRow {
  id: string;
  name: string;
  slug: string;
  order: number;
  lectures: OrderItemRow[];
  modules: OrderItemRow[];
  short_notes: OrderItemRow[];
  dpps: OrderItemRow[];
}

interface ClassOption {
  id: string;
  name: string;
  slug: string;
  order: number;
}

interface SubjectOption {
  id: string;
  name: string;
  slug: string;
  academic_class_id: string;
  academic_class_name: string;
}

interface ProposalItem {
  id: string;
  title: string;
  old_order: number;
  proposed_order: number;
}

interface ProposalSequence {
  scope_type: string;
  scope_id: string;
  scope_label: string;
  is_clean: boolean;
  items: ProposalItem[];
}

interface ChapterOrderPanelProps {
  onSuccess: (msg: string) => void;
  onError: (msg: string) => void;
}

const KIND_TABS: Array<{ key: ContentKind; label: string; field: keyof Pick<ChapterOrderRow, 'lectures' | 'modules' | 'short_notes' | 'dpps'> }> = [
  { key: 'LECTURES', label: 'Lectures', field: 'lectures' },
  { key: 'MODULES', label: 'Modules', field: 'modules' },
  { key: 'SHORT_NOTES', label: 'Short Notes', field: 'short_notes' },
  { key: 'DPP', label: 'DPP', field: 'dpps' },
];

function serializeChapters(chaps: ChapterOrderRow[]): string {
  return JSON.stringify(
    chaps.map((ch) => ({
      id: ch.id,
      lectures: ch.lectures.map((x) => x.id),
      modules: ch.modules.map((x) => x.id),
      short_notes: ch.short_notes.map((x) => x.id),
      dpps: ch.dpps.map((x) => x.id),
    })),
  );
}

export function ChapterOrderPanel({ onSuccess, onError }: ChapterOrderPanelProps) {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [classes, setClasses] = useState<ClassOption[]>([]);
  const [subjects, setSubjects] = useState<SubjectOption[]>([]);
  const [selectedClassId, setSelectedClassId] = useState('');
  const [selectedSubjectId, setSelectedSubjectId] = useState('');

  const [chapters, setChapters] = useState<ChapterOrderRow[]>([]);
  const [savedChapters, setSavedChapters] = useState<ChapterOrderRow[]>([]);
  const [expandedChapId, setExpandedChapId] = useState<string | null>(null);
  const [activeKindByChap, setActiveKindByChap] = useState<Record<string, ContentKind>>({});

  const [dragId, setDragId] = useState<string | null>(null);
  const [draftPos, setDraftPos] = useState<Record<string, string>>({});

  // Cleanup workflow state
  const [undoAvailable, setUndoAvailable] = useState(false);
  const [cleanupOpen, setCleanupOpen] = useState(false);
  const [cleanupLoading, setCleanupLoading] = useState(false);
  const [cleanupSequences, setCleanupSequences] = useState<ProposalSequence[]>([]);
  const [cleanupDragId, setCleanupDragId] = useState<string | null>(null);

  const syncDrafts = useCallback((list: ChapterOrderRow[]) => {
    const next: Record<string, string> = {};
    list.forEach((ch, cIdx) => {
      next[`ch:${ch.id}`] = String(cIdx + 1);
      KIND_TABS.forEach(({ field, key }) => {
        ch[field].forEach((it, iIdx) => {
          next[`${key}:${it.id}`] = String(iIdx + 1);
        });
      });
    });
    setDraftPos(next);
  }, []);

  const loadData = useCallback(
    async (subjectIdParam?: string) => {
      try {
        setLoading(true);
        const url = subjectIdParam
          ? `/admin-panel/chapter-ordering/?subject_id=${encodeURIComponent(subjectIdParam)}`
          : '/admin-panel/chapter-ordering/';
        const res = await apiClient.get<{
          classes: ClassOption[];
          subjects: SubjectOption[];
          selected_subject_id: string;
          chapters: ChapterOrderRow[];
          undo_available: boolean;
        }>(url);

        setClasses(res.classes || []);
        setSubjects(res.subjects || []);
        setSelectedSubjectId(res.selected_subject_id || '');
        const matchedSubj = (res.subjects || []).find((s) => s.id === res.selected_subject_id);
        if (matchedSubj) setSelectedClassId(matchedSubj.academic_class_id);

        const chaps = res.chapters || [];
        setChapters(chaps);
        setSavedChapters(chaps);
        syncDrafts(chaps);
        setUndoAvailable(Boolean(res.undo_available));
      } catch (err) {
        onError(err instanceof ApiError ? err.message : 'Failed to load chapter ordering.');
      } finally {
        setLoading(false);
      }
    },
    [onError, syncDrafts],
  );

  useEffect(() => {
    loadData();
  }, [loadData]);

  const filteredSubjects = useMemo(
    () => (selectedClassId ? subjects.filter((s) => s.academic_class_id === selectedClassId) : subjects),
    [subjects, selectedClassId],
  );

  const hasUnsavedChanges = useMemo(
    () => serializeChapters(chapters) !== serializeChapters(savedChapters),
    [chapters, savedChapters],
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

  const moveChapterLocally = (fromIdx: number, toIdx: number) => {
    if (toIdx < 0 || toIdx >= chapters.length || fromIdx === toIdx) return;
    const next = [...chapters];
    const [moved] = next.splice(fromIdx, 1);
    next.splice(toIdx, 0, moved);
    const renumbered = next.map((ch, idx) => ({ ...ch, order: idx + 1 }));
    setChapters(renumbered);
    syncDrafts(renumbered);
  };

  const moveContentLocally = (chapId: string, kind: ContentKind, fromIdx: number, toIdx: number) => {
    const tabMeta = KIND_TABS.find((t) => t.key === kind)!;
    setChapters((prev) => {
      const next = prev.map((ch) => {
        if (ch.id !== chapId) return ch;
        const arr = [...ch[tabMeta.field]];
        if (toIdx < 0 || toIdx >= arr.length || fromIdx === toIdx) return ch;
        const [moved] = arr.splice(fromIdx, 1);
        arr.splice(toIdx, 0, moved);
        return {
          ...ch,
          [tabMeta.field]: arr.map((it, idx) => ({ ...it, order: idx + 1 })),
        };
      });
      syncDrafts(next);
      return next;
    });
  };

  const handleSaveOrder = async () => {
    if (!selectedSubjectId) return;
    const snapshot = savedChapters;
    try {
      setSaving(true);
      await apiClient.post('/admin-panel/chapter-ordering/reorder-chapters/', {
        subject_id: selectedSubjectId,
        ordered_ids: chapters.map((ch) => ch.id),
      });

      const contentPromises: Promise<unknown>[] = [];
      chapters.forEach((ch) => {
        const orig = savedChapters.find((s) => s.id === ch.id);
        KIND_TABS.forEach(({ key, field }) => {
          const curIds = ch[field].map((x) => x.id);
          const origIds = orig ? orig[field].map((x) => x.id) : [];
          if (curIds.length > 0 && JSON.stringify(curIds) !== JSON.stringify(origIds)) {
            contentPromises.push(
              apiClient.post('/admin-panel/chapter-ordering/reorder-content/', {
                chapter_id: ch.id,
                kind: key,
                ordered_ids: curIds,
              }),
            );
          }
        });
      });
      if (contentPromises.length > 0) {
        await Promise.all(contentPromises);
      }

      setSavedChapters(chapters);
      onSuccess('Chapter and content 1..n order saved.');
    } catch (err) {
      setChapters(snapshot);
      syncDrafts(snapshot);
      onError(err instanceof ApiError ? err.message : 'Failed to save chapter order. Reverted changes.');
    } finally {
      setSaving(false);
    }
  };

  const handleOpenCleanupProposal = async () => {
    try {
      setCleanupOpen(true);
      setCleanupLoading(true);
      const res = await apiClient.get<{ sequences: ProposalSequence[] }>(
        '/admin-panel/chapter-ordering/cleanup/propose/',
      );
      setCleanupSequences(res.sequences || []);
    } catch (err) {
      onError(err instanceof ApiError ? err.message : 'Failed to load cleanup proposal.');
      setCleanupOpen(false);
    } finally {
      setCleanupLoading(false);
    }
  };

  const handleApplyCleanup = async () => {
    try {
      setCleanupLoading(true);
      const overrides: Record<string, string[]> = {};
      cleanupSequences.forEach((seq) => {
        overrides[`${seq.scope_type}:${seq.scope_id}`] = seq.items.map((it) => it.id);
      });
      await apiClient.post('/admin-panel/chapter-ordering/cleanup/apply/', {
        confirm: true,
        overrides,
      });
      setCleanupOpen(false);
      onSuccess('1..n cleanup applied with automatic backup.');
      loadData(selectedSubjectId);
    } catch (err) {
      onError(err instanceof ApiError ? err.message : 'Failed to apply cleanup.');
    } finally {
      setCleanupLoading(false);
    }
  };

  const handleUndoCleanup = async () => {
    try {
      setSaving(true);
      await apiClient.post('/admin-panel/chapter-ordering/cleanup/undo/', {});
      onSuccess('Restored previous order values from backup.');
      loadData(selectedSubjectId);
    } catch (err) {
      onError(err instanceof ApiError ? err.message : 'Failed to undo cleanup.');
    } finally {
      setSaving(false);
    }
  };

  const dirtyProposalSequences = useMemo(
    () => cleanupSequences.filter((s) => !s.is_clean),
    [cleanupSequences],
  );

  return (
    <div className="space-y-6">
      {/* Top Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <select
            aria-label="Select Class"
            value={selectedClassId}
            onChange={(e) => {
              const cid = e.target.value;
              setSelectedClassId(cid);
              const firstSubj = subjects.find((s) => s.academic_class_id === cid);
              if (firstSubj) loadData(firstSubj.id);
            }}
            className="px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
          >
            <option value="">All Classes</option>
            {classes.map((cls) => (
              <option key={cls.id} value={cls.id}>
                {cls.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Select Subject"
            value={selectedSubjectId}
            onChange={(e) => loadData(e.target.value)}
            className="px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
          >
            {filteredSubjects.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>

          {hasUnsavedChanges && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30">
              <AlertTriangle className="w-3.5 h-3.5" />
              Unsaved changes
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href={buildApiUrl('/api/admin-panel/chapter-ordering/cleanup/backup/')}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border border-slate-700 text-slate-200 hover:bg-slate-800"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Backup JSON</span>
          </a>
          <button
            type="button"
            onClick={handleOpenCleanupProposal}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border border-amber-500/40 text-amber-300 hover:bg-amber-500/10 cursor-pointer"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>Cleanup Old Order</span>
          </button>
          {undoAvailable && (
            <button
              type="button"
              onClick={handleUndoCleanup}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border border-rose-500/40 text-rose-300 hover:bg-rose-500/10 cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Undo Cleanup</span>
            </button>
          )}
          <button
            type="button"
            disabled={saving || !hasUnsavedChanges}
            onClick={handleSaveOrder}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-50 cursor-pointer"
          >
            {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
            <span>Save order</span>
          </button>
        </div>
      </div>

      {loading ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-12 text-center text-slate-400">
          <Loader2 className="w-7 h-7 animate-spin mx-auto text-indigo-500 mb-2" />
          <p className="text-sm">Loading chapters...</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Left: Editable Chapter & Content List */}
          <div className="lg:col-span-7 space-y-2.5">
            {chapters.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-800 p-10 text-center text-xs text-slate-400">
                No chapters in this subject yet.
              </div>
            ) : (
              chapters.map((ch, cIdx) => {
                const isExpanded = expandedChapId === ch.id;
                const activeKind = activeKindByChap[ch.id] || 'LECTURES';
                const activeTabMeta = KIND_TABS.find((t) => t.key === activeKind)!;
                const contentItems = ch[activeTabMeta.field];

                return (
                  <div
                    key={ch.id}
                    draggable
                    onDragStart={() => setDragId(`ch:${ch.id}`)}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={() => {
                      if (!dragId || !dragId.startsWith('ch:')) return;
                      const srcId = dragId.slice(3);
                      const fromIdx = chapters.findIndex((x) => x.id === srcId);
                      if (fromIdx !== -1) moveChapterLocally(fromIdx, cIdx);
                      setDragId(null);
                    }}
                    onDragEnd={() => setDragId(null)}
                    className="rounded-2xl border border-slate-800 bg-slate-900/60 overflow-hidden"
                  >
                    <div className="flex items-center gap-2.5 p-3">
                      <GripVertical className="w-4 h-4 text-slate-500 cursor-grab shrink-0" />

                      <input
                        type="number"
                        min={1}
                        max={chapters.length}
                        aria-label={`Position for chapter ${ch.name}`}
                        value={draftPos[`ch:${ch.id}`] ?? String(cIdx + 1)}
                        onChange={(e) =>
                          setDraftPos((prev) => ({ ...prev, [`ch:${ch.id}`]: e.target.value }))
                        }
                        onBlur={(e) => {
                          const p = parseInt(e.target.value, 10);
                          if (Number.isNaN(p) || p < 1 || p > chapters.length) {
                            setDraftPos((prev) => ({ ...prev, [`ch:${ch.id}`]: String(cIdx + 1) }));
                            return;
                          }
                          moveChapterLocally(cIdx, p - 1);
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            const p = parseInt((e.target as HTMLInputElement).value, 10);
                            if (!Number.isNaN(p) && p >= 1 && p <= chapters.length) {
                              moveChapterLocally(cIdx, p - 1);
                            }
                          }
                        }}
                        className="w-14 px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs font-bold text-center text-white"
                      />

                      <button
                        type="button"
                        onClick={() => setExpandedChapId(isExpanded ? null : ch.id)}
                        className="flex-1 min-w-0 flex items-center gap-2 text-left cursor-pointer"
                      >
                        {isExpanded ? (
                          <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
                        ) : (
                          <ChevronRight className="w-4 h-4 text-slate-400 shrink-0" />
                        )}
                        <div className="min-w-0">
                          <p className="text-xs font-bold text-white truncate">{ch.name}</p>
                          <p className="text-[11px] text-slate-400">
                            {ch.lectures.length} Lec · {ch.modules.length} Mod · {ch.short_notes.length} Notes · {ch.dpps.length} DPP
                          </p>
                        </div>
                      </button>

                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          aria-label={`Move ${ch.name} up`}
                          disabled={cIdx === 0}
                          onClick={() => moveChapterLocally(cIdx, cIdx - 1)}
                          className="p-1.5 rounded-lg border border-slate-800 text-slate-300 hover:text-white disabled:opacity-30"
                        >
                          <ArrowUp className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Move ${ch.name} down`}
                          disabled={cIdx === chapters.length - 1}
                          onClick={() => moveChapterLocally(cIdx, cIdx + 1)}
                          className="p-1.5 rounded-lg border border-slate-800 text-slate-300 hover:text-white disabled:opacity-30"
                        >
                          <ArrowDown className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    {/* Expanded Chapter Content Ordering */}
                    {isExpanded && (
                      <div className="border-t border-slate-800 bg-slate-950/60 p-4 space-y-3">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          {KIND_TABS.map((t) => (
                            <button
                              key={t.key}
                              type="button"
                              onClick={() =>
                                setActiveKindByChap((prev) => ({ ...prev, [ch.id]: t.key }))
                              }
                              className={`px-3 py-1 rounded-lg text-[11px] font-bold cursor-pointer ${
                                activeKind === t.key
                                  ? 'bg-amber-400 text-slate-950'
                                  : 'bg-slate-900 text-slate-400 hover:text-white border border-slate-800'
                              }`}
                            >
                              {t.label} ({ch[t.field].length})
                            </button>
                          ))}
                        </div>

                        {contentItems.length === 0 ? (
                          <p className="text-[11px] text-slate-500 py-3">
                            No {activeTabMeta.label} in this chapter.
                          </p>
                        ) : (
                          <div className="space-y-1.5">
                            {contentItems.map((it, iIdx) => (
                              <div
                                key={it.id}
                                draggable
                                onDragStart={(e) => {
                                  e.stopPropagation();
                                  setDragId(`${activeKind}:${it.id}`);
                                }}
                                onDragOver={(e) => e.preventDefault()}
                                onDrop={(e) => {
                                  e.stopPropagation();
                                  if (!dragId || !dragId.startsWith(`${activeKind}:`)) return;
                                  const srcId = dragId.slice(activeKind.length + 1);
                                  const fromIdx = contentItems.findIndex((x) => x.id === srcId);
                                  if (fromIdx !== -1) moveContentLocally(ch.id, activeKind, fromIdx, iIdx);
                                  setDragId(null);
                                }}
                                className="flex items-center gap-2 p-2 rounded-xl border border-slate-800 bg-slate-900/70"
                              >
                                <GripVertical className="w-3.5 h-3.5 text-slate-500 cursor-grab shrink-0" />
                                <input
                                  type="number"
                                  min={1}
                                  max={contentItems.length}
                                  aria-label={`Position for ${it.title}`}
                                  value={draftPos[`${activeKind}:${it.id}`] ?? String(iIdx + 1)}
                                  onChange={(e) =>
                                    setDraftPos((prev) => ({
                                      ...prev,
                                      [`${activeKind}:${it.id}`]: e.target.value,
                                    }))
                                  }
                                  onBlur={(e) => {
                                    const p = parseInt(e.target.value, 10);
                                    if (!Number.isNaN(p) && p >= 1 && p <= contentItems.length) {
                                      moveContentLocally(ch.id, activeKind, iIdx, p - 1);
                                    } else {
                                      setDraftPos((prev) => ({
                                        ...prev,
                                        [`${activeKind}:${it.id}`]: String(iIdx + 1),
                                      }));
                                    }
                                  }}
                                  className="w-12 px-1.5 py-1 rounded bg-slate-950 border border-slate-700 text-[11px] font-bold text-center text-white"
                                />
                                <span className="flex-1 text-xs text-slate-200 truncate">{it.title}</span>
                                <button
                                  type="button"
                                  aria-label={`Move ${it.title} up`}
                                  disabled={iIdx === 0}
                                  onClick={() => moveContentLocally(ch.id, activeKind, iIdx, iIdx - 1)}
                                  className="p-1 rounded border border-slate-800 text-slate-300 disabled:opacity-30"
                                >
                                  <ArrowUp className="w-3 h-3" />
                                </button>
                                <button
                                  type="button"
                                  aria-label={`Move ${it.title} down`}
                                  disabled={iIdx === contentItems.length - 1}
                                  onClick={() => moveContentLocally(ch.id, activeKind, iIdx, iIdx + 1)}
                                  className="p-1 rounded border border-slate-800 text-slate-300 disabled:opacity-30"
                                >
                                  <ArrowDown className="w-3 h-3" />
                                </button>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>

          {/* Right: Live Student Chapter List Preview */}
          <div className="lg:col-span-5 rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-3 h-fit">
            <h3 className="text-sm font-bold text-white">Live Student Chapter List Preview</h3>
            <p className="text-xs text-slate-400">
              Chapters and tabs (Lectures, Modules, Short Notes, DPP) appear in this exact 1..n order for students.
            </p>
            <div className="space-y-2 pt-2">
              {chapters.map((ch, idx) => (
                <div
                  key={ch.id}
                  className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-2"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span className="w-6 h-6 rounded-lg bg-amber-400/15 text-amber-300 text-xs font-bold flex items-center justify-center shrink-0">
                      {idx + 1}
                    </span>
                    <span className="text-xs font-semibold text-white truncate">{ch.name}</span>
                  </div>
                  <span className="text-[10px] text-slate-400 shrink-0">
                    {ch.lectures.length}L / {ch.modules.length}M / {ch.short_notes.length}N / {ch.dpps.length}D
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Cleanup Proposal Preview Modal */}
      {cleanupOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="max-w-3xl w-full max-h-[85vh] rounded-2xl border border-slate-800 bg-slate-900 flex flex-col overflow-hidden shadow-2xl">
            <div className="p-5 border-b border-slate-800 flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-white">Cleanup Proposal Preview</h3>
                <p className="text-xs text-slate-400">
                  Drag rows to adjust before applying. Applying creates a backup snapshot automatically and changes ONLY order numbers.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setCleanupOpen(false)}
                className="text-xs text-slate-400 hover:text-white"
              >
                Close
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-5 flex-1">
              {cleanupLoading ? (
                <div className="py-10 text-center text-slate-400">
                  <Loader2 className="w-6 h-6 animate-spin mx-auto" />
                </div>
              ) : dirtyProposalSequences.length === 0 ? (
                <p className="text-sm text-emerald-300 text-center py-8">
                  All chapters and content sequences are already clean 1..n!
                </p>
              ) : (
                dirtyProposalSequences.map((seq, sIdx) => (
                  <div key={`${seq.scope_type}:${seq.scope_id}`} className="space-y-2">
                    <h4 className="text-xs font-bold text-amber-300">
                      [{seq.scope_type}] {seq.scope_label}
                    </h4>
                    <div className="rounded-xl border border-slate-800 overflow-hidden">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-slate-950 text-slate-400">
                          <tr>
                            <th className="p-2 w-16">Old</th>
                            <th className="p-2 w-20">Proposed</th>
                            <th className="p-2">Title</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/70">
                          {seq.items.map((row, rIdx) => (
                            <tr
                              key={row.id}
                              draggable
                              onDragStart={() => setCleanupDragId(`${sIdx}:${row.id}`)}
                              onDragOver={(e) => e.preventDefault()}
                              onDrop={() => {
                                if (!cleanupDragId || !cleanupDragId.startsWith(`${sIdx}:`)) return;
                                const srcId = cleanupDragId.split(':')[1];
                                const fromIdx = seq.items.findIndex((x) => x.id === srcId);
                                if (fromIdx === -1 || fromIdx === rIdx) return;
                                setCleanupSequences((prev) =>
                                  prev.map((itemSeq, idx) => {
                                    if (idx !== sIdx) return itemSeq;
                                    const arr = [...itemSeq.items];
                                    const [moved] = arr.splice(fromIdx, 1);
                                    arr.splice(rIdx, 0, moved);
                                    return {
                                      ...itemSeq,
                                      items: arr.map((it, p) => ({ ...it, proposed_order: p + 1 })),
                                    };
                                  }),
                                );
                                setCleanupDragId(null);
                              }}
                              className="hover:bg-slate-800/40 cursor-grab"
                            >
                              <td className="p-2 font-mono text-slate-400">{row.old_order}</td>
                              <td className="p-2 font-mono font-bold text-emerald-300">{row.proposed_order}</td>
                              <td className="p-2 text-white">{row.title}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ))
              )}
            </div>

            <div className="p-4 border-t border-slate-800 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setCleanupOpen(false)}
                className="px-4 py-2 rounded-xl text-xs font-semibold border border-slate-700 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={cleanupLoading || dirtyProposalSequences.length === 0}
                onClick={handleApplyCleanup}
                className="px-4 py-2 rounded-xl text-xs font-bold bg-amber-400 text-slate-950 hover:bg-amber-300 disabled:opacity-50 cursor-pointer"
              >
                Confirm &amp; Apply 1..n Cleanup
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
