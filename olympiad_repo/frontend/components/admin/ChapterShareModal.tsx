'use client';

import React, { useState, useEffect, useMemo } from 'react';
import { apiClient, ApiError } from '@/lib/api-client';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import {
  X,
  Share2,
  Copy,
  Link as LinkIcon,
  ChevronDown,
  ChevronRight,
  CheckCircle2,
  AlertCircle,
  Loader2,
  Layers,
  FolderTree,
  BookOpen,
} from 'lucide-react';

interface AcademicTreeSubject {
  id: string | number;
  name: string;
  slug: string;
}

interface AcademicTreeClass {
  id: string;
  name: string;
  code: string;
  subjects: AcademicTreeSubject[];
}

interface AcademicTreeExam {
  id: string;
  name: string;
  slug: string;
  classes: AcademicTreeClass[];
}

export interface ChapterShareModalProps {
  isOpen: boolean;
  onClose: () => void;
  chapter: {
    id: string;
    name: string;
    subject?: string | number;
    subject_id?: string | number;
    subject_name?: string;
  } | null;
  onSuccess?: () => void;
}

export function ChapterShareModal({
  isOpen,
  onClose,
  chapter,
  onSuccess,
}: ChapterShareModalProps) {
  const [tree, setTree] = useState<AcademicTreeExam[]>([]);
  const [isLoadingTree, setIsLoadingTree] = useState(false);
  const [selectedSubjectIds, setSelectedSubjectIds] = useState<Set<string | number>>(new Set());
  const [mode, setMode] = useState<'LINK' | 'COPY'>('LINK');
  const [expandedExams, setExpandedExams] = useState<Set<string>>(new Set());
  const [expandedClasses, setExpandedClasses] = useState<Set<string>>(new Set());
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  const currentSubjectId = useMemo(() => {
    if (!chapter) return null;
    return chapter.subject_id || chapter.subject || null;
  }, [chapter]);

  useEffect(() => {
    if (!isOpen) {
      setSelectedSubjectIds(new Set());
      setFeedback(null);
      return;
    }

    const loadTree = async () => {
      setIsLoadingTree(true);
      try {
        const res = await apiClient.get<AcademicTreeExam[]>('/admin-panel/chapters/academic-tree/');
        setTree(res || []);
        // Automatically expand all exams and classes by default
        const examIds = new Set<string>();
        const classIds = new Set<string>();
        (res || []).forEach((e) => {
          examIds.add(e.id);
          e.classes?.forEach((c) => classIds.add(c.id));
        });
        setExpandedExams(examIds);
        setExpandedClasses(classIds);
      } catch (err: unknown) {
        setFeedback({
          type: 'error',
          message: err instanceof ApiError ? err.message : 'Failed to load academic hierarchy tree.',
        });
      } finally {
        setIsLoadingTree(false);
      }
    };

    loadTree();
  }, [isOpen]);

  if (!isOpen || !chapter) return null;

  const toggleExam = (examId: string) => {
    setExpandedExams((prev) => {
      const next = new Set(prev);
      if (next.has(examId)) next.delete(examId);
      else next.add(examId);
      return next;
    });
  };

  const toggleClass = (classId: string) => {
    setExpandedClasses((prev) => {
      const next = new Set(prev);
      if (next.has(classId)) next.delete(classId);
      else next.add(classId);
      return next;
    });
  };

  const toggleSubject = (subjectId: string | number) => {
    if (String(subjectId) === String(currentSubjectId)) return;
    setSelectedSubjectIds((prev) => {
      const next = new Set(prev);
      if (next.has(subjectId)) next.delete(subjectId);
      else next.add(subjectId);
      return next;
    });
  };

  const selectAllInClass = (cls: AcademicTreeClass) => {
    setSelectedSubjectIds((prev) => {
      const next = new Set(prev);
      const eligible = cls.subjects.filter((s) => String(s.id) !== String(currentSubjectId));
      const allSelected = eligible.every((s) => next.has(s.id));
      if (allSelected) {
        eligible.forEach((s) => next.delete(s.id));
      } else {
        eligible.forEach((s) => next.add(s.id));
      }
      return next;
    });
  };

  const handleSubmit = async () => {
    if (selectedSubjectIds.size === 0) {
      setFeedback({ type: 'error', message: 'Please select at least one target subject.' });
      return;
    }

    setIsSubmitting(true);
    setFeedback(null);

    try {
      const res = await apiClient.post<{
        created_count: number;
        skipped_count: number;
        created?: Array<{ chapter_name: string; subject_name: string }>;
      }>(`/admin-panel/chapters/${chapter.id}/share/`, {
        target_subject_ids: Array.from(selectedSubjectIds),
        mode,
      });

      setFeedback({
        type: 'success',
        message: `Successfully shared to ${res.created_count} subject(s)${
          res.skipped_count ? ` (${res.skipped_count} skipped as already shared)` : ''
        }.`,
      });

      setTimeout(() => {
        onSuccess?.();
        onClose();
      }, 1200);
    } catch (err: unknown) {
      setFeedback({
        type: 'error',
        message: err instanceof ApiError ? err.message : 'Failed to share chapter.',
      });
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm animate-in fade-in duration-200">
      <div className="relative w-full max-w-2xl bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="p-5 border-b border-slate-800 flex items-center justify-between bg-slate-900/90">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-indigo-500/10 border border-indigo-500/20 text-indigo-400">
              <Share2 className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base font-bold text-white">Share Chapter Across Exams</h2>
                <Badge variant="blue" className="text-[10px] uppercase">
                  {mode}
                </Badge>
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                Sharing: <b className="text-slate-200">&ldquo;{chapter.name}&rdquo;</b>
                {chapter.subject_name ? ` (${chapter.subject_name})` : ''}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 text-slate-400 hover:text-white rounded-lg hover:bg-slate-800 transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="p-5 overflow-y-auto space-y-5 flex-1">
          {/* Feedback */}
          {feedback && (
            <div
              className={`p-3.5 rounded-xl border flex items-center gap-2.5 text-xs ${
                feedback.type === 'success'
                  ? 'bg-emerald-950/30 border-emerald-500/40 text-emerald-300'
                  : 'bg-rose-950/30 border-rose-500/40 text-rose-300'
              }`}
            >
              {feedback.type === 'success' ? (
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
              ) : (
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
              )}
              <span>{feedback.message}</span>
            </div>
          )}

          {/* Mode Selector */}
          <div>
            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
              1. Choose Sharing Mode
            </label>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div
                onClick={() => setMode('LINK')}
                className={`p-3.5 rounded-xl border cursor-pointer transition-all ${
                  mode === 'LINK'
                    ? 'bg-indigo-950/40 border-indigo-500/80 shadow-md ring-1 ring-indigo-500/30'
                    : 'bg-slate-950/40 border-slate-800 hover:border-slate-700 text-slate-400'
                }`}
              >
                <div className="flex items-center gap-2 mb-1.5">
                  <div
                    className={`w-4 h-4 rounded-full border flex items-center justify-center ${
                      mode === 'LINK'
                        ? 'border-indigo-400 bg-indigo-500'
                        : 'border-slate-600 bg-slate-900'
                    }`}
                  >
                    {mode === 'LINK' && <div className="w-1.5 h-1.5 rounded-full bg-white" />}
                  </div>
                  <span className="text-xs font-bold text-white flex items-center gap-1.5">
                    <LinkIcon className="w-3.5 h-3.5 text-indigo-400" />
                    LINK (Recommended)
                  </span>
                </div>
                <p className="text-[11px] text-slate-400 leading-relaxed pl-6">
                  Points directly to the same Lectures and Videos. <b>Fix once, updated everywhere.</b> Student progress stays strictly per course.
                </p>
              </div>

              <div
                onClick={() => setMode('COPY')}
                className={`p-3.5 rounded-xl border cursor-pointer transition-all ${
                  mode === 'COPY'
                    ? 'bg-amber-950/40 border-amber-500/80 shadow-md ring-1 ring-amber-500/30'
                    : 'bg-slate-950/40 border-slate-800 hover:border-slate-700 text-slate-400'
                }`}
              >
                <div className="flex items-center gap-2 mb-1.5">
                  <div
                    className={`w-4 h-4 rounded-full border flex items-center justify-center ${
                      mode === 'COPY'
                        ? 'border-amber-400 bg-amber-500'
                        : 'border-slate-600 bg-slate-900'
                    }`}
                  >
                    {mode === 'COPY' && <div className="w-1.5 h-1.5 rounded-full bg-white" />}
                  </div>
                  <span className="text-xs font-bold text-white flex items-center gap-1.5">
                    <Copy className="w-3.5 h-3.5 text-amber-400" />
                    COPY (Independent Clone)
                  </span>
                </div>
                <p className="text-[11px] text-slate-400 leading-relaxed pl-6">
                  Creates an independent editable copy of lectures &amp; videos. Reuses existing video sources &amp; PDFs. <b>Nothing is re-uploaded.</b>
                </p>
              </div>
            </div>
          </div>

          {/* Academic Tree Picker */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <label className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                2. Select Target Subject(s) ({selectedSubjectIds.size} selected)
              </label>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    const examIds = new Set<string>();
                    const classIds = new Set<string>();
                    tree.forEach((e) => {
                      examIds.add(e.id);
                      e.classes?.forEach((c) => classIds.add(c.id));
                    });
                    setExpandedExams(examIds);
                    setExpandedClasses(classIds);
                  }}
                  className="text-[11px] text-indigo-400 hover:text-indigo-300"
                >
                  Expand All
                </button>
                <span className="text-slate-600">&bull;</span>
                <button
                  type="button"
                  onClick={() => {
                    setExpandedExams(new Set());
                    setExpandedClasses(new Set());
                  }}
                  className="text-[11px] text-slate-400 hover:text-slate-300"
                >
                  Collapse All
                </button>
              </div>
            </div>

            {isLoadingTree ? (
              <div className="p-8 rounded-xl bg-slate-950/50 border border-slate-800 text-center text-xs text-slate-500 flex items-center justify-center gap-2">
                <Loader2 className="w-4 h-4 animate-spin text-indigo-500" />
                Loading academic hierarchy...
              </div>
            ) : tree.length === 0 ? (
              <div className="p-8 rounded-xl bg-slate-950/50 border border-slate-800 text-center text-xs text-slate-500">
                No active exams or classes found.
              </div>
            ) : (
              <div className="border border-slate-800 rounded-xl bg-slate-950/40 divide-y divide-slate-800/80 max-h-72 overflow-y-auto">
                {tree.map((exam) => {
                  const isExamExpanded = expandedExams.has(exam.id);
                  return (
                    <div key={exam.id} className="p-2.5">
                      {/* Exam Header */}
                      <button
                        type="button"
                        onClick={() => toggleExam(exam.id)}
                        className="w-full flex items-center gap-2 text-left py-1 px-1.5 rounded hover:bg-slate-800/60 transition-colors"
                      >
                        {isExamExpanded ? (
                          <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
                        ) : (
                          <ChevronRight className="w-4 h-4 text-slate-400 shrink-0" />
                        )}
                        <FolderTree className="w-4 h-4 text-indigo-400 shrink-0" />
                        <span className="text-xs font-bold text-white uppercase tracking-wide">
                          {exam.name}
                        </span>
                        <span className="text-[10px] text-slate-500 ml-auto font-mono">
                          {exam.classes?.length || 0} classes
                        </span>
                      </button>

                      {/* Classes Under Exam */}
                      {isExamExpanded && (
                        <div className="pl-6 pt-1.5 space-y-2">
                          {(exam.classes || []).map((cls) => {
                            const isClassExpanded = expandedClasses.has(cls.id);
                            const eligibleSubjects = (cls.subjects || []).filter(
                              (s) => String(s.id) !== String(currentSubjectId)
                            );
                            const selectedInClass = eligibleSubjects.filter((s) =>
                              selectedSubjectIds.has(s.id)
                            ).length;
                            const allSelected =
                              eligibleSubjects.length > 0 &&
                              selectedInClass === eligibleSubjects.length;

                            return (
                              <div
                                key={cls.id}
                                className="border border-slate-800/60 rounded-lg p-2 bg-slate-900/40"
                              >
                                <div className="flex items-center justify-between">
                                  <button
                                    type="button"
                                    onClick={() => toggleClass(cls.id)}
                                    className="flex items-center gap-1.5 text-left py-0.5 hover:text-slate-200"
                                  >
                                    {isClassExpanded ? (
                                      <ChevronDown className="w-3.5 h-3.5 text-slate-500" />
                                    ) : (
                                      <ChevronRight className="w-3.5 h-3.5 text-slate-500" />
                                    )}
                                    <Layers className="w-3.5 h-3.5 text-sky-400" />
                                    <span className="text-xs font-semibold text-slate-200">
                                      {cls.name}
                                    </span>
                                  </button>

                                  {eligibleSubjects.length > 0 && (
                                    <button
                                      type="button"
                                      onClick={() => selectAllInClass(cls)}
                                      className="text-[10px] font-medium text-indigo-400 hover:text-indigo-300"
                                    >
                                      {allSelected ? 'Deselect All' : 'Select All'}
                                    </button>
                                  )}
                                </div>

                                {/* Subjects List */}
                                {isClassExpanded && (
                                  <div className="pl-5 pt-2 grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                                    {(cls.subjects || []).map((subj) => {
                                      const isCurrent =
                                        String(subj.id) === String(currentSubjectId);
                                      const isChecked = selectedSubjectIds.has(subj.id);

                                      return (
                                        <label
                                          key={subj.id}
                                          className={`flex items-center gap-2 p-1.5 rounded border text-xs cursor-pointer select-none transition-all ${
                                            isCurrent
                                              ? 'opacity-40 cursor-not-allowed bg-slate-950/20 border-slate-900 text-slate-500'
                                              : isChecked
                                              ? 'bg-indigo-950/40 border-indigo-700/60 text-white font-medium'
                                              : 'bg-slate-950/40 border-slate-800/80 text-slate-300 hover:border-slate-700'
                                          }`}
                                        >
                                          <input
                                            type="checkbox"
                                            checked={isChecked}
                                            disabled={isCurrent}
                                            onChange={() => toggleSubject(subj.id)}
                                            className="w-3.5 h-3.5 rounded border-slate-700 bg-slate-900 text-indigo-600 focus:ring-indigo-500"
                                          />
                                          <BookOpen className="w-3 h-3 text-slate-400 shrink-0" />
                                          <span className="truncate">{subj.name}</span>
                                          {isCurrent && (
                                            <span className="text-[10px] text-amber-400/80 ml-auto shrink-0 font-sans">
                                              (Source)
                                            </span>
                                          )}
                                        </label>
                                      );
                                    })}
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="p-4 border-t border-slate-800 bg-slate-900/90 flex items-center justify-between gap-3">
          <p className="text-[11px] text-slate-500">
            Target subjects are identified strictly by immutable ID.
          </p>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onClose}
              disabled={isSubmitting}
              className="border-slate-800 text-xs"
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="primary"
              size="sm"
              onClick={handleSubmit}
              disabled={isSubmitting || selectedSubjectIds.size === 0}
              className="bg-indigo-600 hover:bg-indigo-700 text-xs gap-1.5"
            >
              {isSubmitting ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Share2 className="w-3.5 h-3.5" />
              )}
              <span>
                Share Chapter {selectedSubjectIds.size > 0 ? `(${selectedSubjectIds.size})` : ''}
              </span>
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
