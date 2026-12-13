'use client';

import React, { useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Folder,
  BookOpen,
  Layers,
  Plus,
  Check,
  X,
  Loader2,
  Library,
  Trash2,
  Edit2,
  GitMerge,
} from 'lucide-react';
import { apiClient } from '@/lib/api-client';
import { Badge } from '@/components/ui/badge';
import { TreeClass, TreeSelection } from './types';

interface QuestionTreeProps {
  tree: TreeClass[];
  selection: TreeSelection;
  onSelect: (selection: TreeSelection) => void;
  onRefreshTree: () => Promise<void>;
  isLoading?: boolean;
}

export const QuestionTree: React.FC<QuestionTreeProps> = ({
  tree,
  selection,
  onSelect,
  onRefreshTree,
  isLoading = false,
}) => {
  // Expanded state by node key: "exam_<id>", "class_<id>", "subj_<id>"
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  // Inline creation states
  const [creatingUnder, setCreatingUnder] = useState<{
    type: 'CLASS' | 'SUBJECT' | 'CHAPTER';
    parentId?: string | number;
    parentName?: string;
  } | null>(null);

  const [newItemName, setNewItemName] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [inlineError, setInlineError] = useState('');
  const [deletingKey, setDeletingKey] = useState<string | null>(null);

  // Inline rename state
  const [renamingNode, setRenamingNode] = useState<{
    type: 'CLASS' | 'SUBJECT' | 'CHAPTER';
    id: string | number;
    originalName: string;
    siblingNames: string[];
    classId?: string;
    subjectId?: string;
  } | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [isRenaming, setIsRenaming] = useState(false);

  // Merge class modal state
  const [mergeSource, setMergeSource] = useState<TreeClass | null>(null);
  const [mergeTargetId, setMergeTargetId] = useState('');
  const [mergePreview, setMergePreview] = useState<{
    counts: {
      subjects: number;
      chapters: number;
      questions: number;
      lectures: number;
      content_items: number;
      tests: number;
      courses: number;
    };
    collisions: Array<{ source_subject: string; target_subject: string }>;
  } | null>(null);
  const [isLoadingMergePreview, setIsLoadingMergePreview] = useState(false);
  const [isMerging, setIsMerging] = useState(false);
  const [mergeError, setMergeError] = useState('');

  const QUICK_CLASS_NAMES = ['Class 6', 'Class 7', 'Class 8', 'Class 9', 'Class 10', 'Class 11', 'Class 12'];
  const existingClassNamesLower = new Set(tree.map((c) => c.name.trim().toLowerCase()));
  const availableQuickClasses = QUICK_CLASS_NAMES.filter(
    (clsName) => !existingClassNamesLower.has(clsName.toLowerCase())
  );

  const toggleExpand = (key: string) => {
    setExpanded((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const slugify = (text: string) =>
    text
      .toLowerCase()
      .trim()
      .replace(/[^\w\s-]/g, '')
      .replace(/[\s_-]+/g, '-')
      .replace(/^-+|-+$/g, '');

  const extractApiError = (err: unknown, fallback: string) => {
    let msg = fallback;
    if (err && typeof err === 'object') {
      const errorObj = err as Record<string, unknown>;
      if (typeof errorObj.message === 'string' && errorObj.message) {
        msg = errorObj.message;
      }
      if (errorObj.data && typeof errorObj.data === 'object') {
        const fieldErrors = Object.entries(errorObj.data as Record<string, unknown>)
          .map(([field, errVal]) => {
            const strVal = Array.isArray(errVal) ? errVal.join(' ') : String(errVal);
            return `${field}: ${strVal}`;
          })
          .join(' | ');
        if (fieldErrors) {
          msg = fieldErrors;
        }
      }
    } else if (err instanceof Error) {
      msg = err.message;
    }
    return msg;
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!creatingUnder) return;

    const name = newItemName.replace(/\s+/g, ' ').trim();
    if (!name) {
      setInlineError('Name cannot be empty.');
      return;
    }
    if (creatingUnder.type === 'CLASS') {
      if (name.length > 50) {
        setInlineError('Class name must be 50 characters or fewer.');
        return;
      }
      if (existingClassNamesLower.has(name.toLowerCase())) {
        setInlineError(`Class "${name}" already exists.`);
        return;
      }
    }

    setIsSubmitting(true);
    setInlineError('');

    try {
      const slug = slugify(name);

      if (creatingUnder.type === 'CLASS') {
        const created = await apiClient.post<{ id: string; name: string }>('/admin-panel/classes/', {
          name,
        });
        setCreatingUnder(null);
        setNewItemName('');
        await onRefreshTree();
        if (created?.id) {
          setExpanded((prev) => ({ ...prev, [`class_${created.id}`]: true }));
          onSelect({
            level: 'CLASS',
            id: created.id,
            name: created.name || name,
            classId: created.id,
          });
        }
        return;
      } else if (creatingUnder.type === 'SUBJECT') {
        await apiClient.post('/admin-panel/subjects/', {
          academic_class: creatingUnder.parentId,
          name,
          slug,
        });
      } else if (creatingUnder.type === 'CHAPTER') {
        await apiClient.post('/admin-panel/chapters/', {
          subject: creatingUnder.parentId,
          name,
          slug,
        });
      }

      setCreatingUnder(null);
      setNewItemName('');
      await onRefreshTree();
    } catch (err: unknown) {
      setInlineError(extractApiError(err, 'Failed to create item.'));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleRenameSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!renamingNode) return;
    const trimmed = renameValue.replace(/\s+/g, ' ').trim();
    if (!trimmed) {
      setInlineError('Name cannot be empty.');
      return;
    }
    if (renamingNode.type === 'CLASS' && trimmed.length > 50) {
      setInlineError('Class name must be 50 characters or fewer.');
      return;
    }
    if (
      trimmed.toLowerCase() !== renamingNode.originalName.trim().toLowerCase() &&
      renamingNode.siblingNames.some((s) => s.trim().toLowerCase() === trimmed.toLowerCase())
    ) {
      setInlineError(`"${trimmed}" already exists.`);
      return;
    }

    setIsRenaming(true);
    setInlineError('');
    try {
      const endpoint =
        renamingNode.type === 'CLASS'
          ? `/admin-panel/classes/${renamingNode.id}/`
          : renamingNode.type === 'SUBJECT'
          ? `/admin-panel/subjects/${renamingNode.id}/`
          : `/admin-panel/chapters/${renamingNode.id}/`;
      const updated = await apiClient.patch<{ id: string | number; name: string }>(endpoint, {
        name: trimmed,
      });
      const finalName = updated?.name || trimmed;
      const wasSelected =
        selection.level === renamingNode.type && String(selection.id) === String(renamingNode.id);
      setRenamingNode(null);
      setRenameValue('');
      await onRefreshTree();
      if (wasSelected) {
        onSelect({
          ...selection,
          name: finalName,
        });
      }
    } catch (err: unknown) {
      setInlineError(extractApiError(err, 'Failed to rename item.'));
    } finally {
      setIsRenaming(false);
    }
  };

  const handleFetchMergePreview = async (source: TreeClass, targetId: string) => {
    setMergeTargetId(targetId);
    setMergePreview(null);
    setMergeError('');
    if (!targetId) return;
    setIsLoadingMergePreview(true);
    try {
      const preview = await apiClient.post<{
        counts: NonNullable<typeof mergePreview>['counts'];
        collisions: NonNullable<typeof mergePreview>['collisions'];
      }>(`/admin-panel/classes/${source.id}/merge/`, {
        into: targetId,
        confirm: false,
      });
      setMergePreview({ counts: preview.counts, collisions: preview.collisions || [] });
    } catch (err: unknown) {
      setMergeError(extractApiError(err, 'Failed to load merge preview.'));
    } finally {
      setIsLoadingMergePreview(false);
    }
  };

  const handleConfirmMerge = async () => {
    if (!mergeSource || !mergeTargetId) return;
    setIsMerging(true);
    setMergeError('');
    try {
      const res = await apiClient.post<{
        merged: boolean;
        target: { id: string; name: string };
      }>(`/admin-panel/classes/${mergeSource.id}/merge/`, {
        into: mergeTargetId,
        confirm: true,
      });
      setMergeSource(null);
      setMergeTargetId('');
      setMergePreview(null);
      await onRefreshTree();
      if (res?.target?.id) {
        setExpanded((prev) => ({ ...prev, [`class_${res.target.id}`]: true }));
        onSelect({
          level: 'CLASS',
          id: res.target.id,
          name: res.target.name,
          classId: res.target.id,
        });
      }
    } catch (err: unknown) {
      setMergeError(extractApiError(err, 'Merge failed.'));
    } finally {
      setIsMerging(false);
    }
  };

  const handleDeleteNode = async (
    e: React.MouseEvent,
    type: 'CLASS' | 'SUBJECT' | 'CHAPTER',
    id: string | number,
    name: string,
    clsNode?: TreeClass
  ) => {
    e.stopPropagation();
    let confirmMsg = `Delete ${type.toLowerCase()} "${name}" and all its nested items? This cannot be undone.`;
    if (type === 'CLASS' && clsNode) {
      const subjCount = clsNode.subjects?.length || 0;
      const chapCount = (clsNode.subjects || []).reduce(
        (acc, s) => acc + (s.chapters?.length || 0),
        0
      );
      const qCount = clsNode.questions_count || 0;
      confirmMsg = `Delete class "${name}"? This will permanently delete ${subjCount} subject(s), ${chapCount} chapter(s), and ${qCount} question(s). This cannot be undone.`;
    }
    if (!window.confirm(confirmMsg)) return;
    const key = `${type}_${id}`;
    setDeletingKey(key);
    setInlineError('');
    try {
      const endpoint =
        type === 'CLASS'
          ? `/admin-panel/classes/${id}/?confirm=true`
          : type === 'SUBJECT'
          ? `/admin-panel/subjects/${id}/?confirm=true`
          : `/admin-panel/chapters/${id}/?confirm=true`;
      await apiClient.delete(endpoint);
      if (selection.level === type && String(selection.id) === String(id)) {
        onSelect({ level: 'ALL' });
      }
      await onRefreshTree();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : `Failed to delete ${type.toLowerCase()}.`;
      setInlineError(msg);
    } finally {
      setDeletingKey(null);
    }
  };

  const isSelected = (level: TreeSelection['level'], id?: string | number) => {
    if (level === 'ALL') return selection.level === 'ALL';
    return selection.level === level && String(selection.id) === String(id);
  };

  return (
    <div className="flex flex-col h-full bg-slate-900/70 border border-slate-800 rounded-2xl overflow-hidden shadow-sm">
      {/* Header */}
      <div className="p-3.5 border-b border-slate-800/80 bg-slate-950/40 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Library className="w-4 h-4 text-brand-400" />
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            Syllabus Library
          </h3>
        </div>
        <button
          type="button"
          onClick={() => {
            setCreatingUnder({ type: 'CLASS' });
            setNewItemName('');
            setInlineError('');
          }}
          title="Add Academic Class"
          className="text-xs text-brand-400 hover:text-brand-300 flex items-center gap-1 font-semibold hover:bg-slate-800/80 px-2 py-1 rounded-lg transition-colors"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>Class</span>
        </button>
      </div>

      {/* Tree Content */}
      <div className="flex-1 overflow-y-auto p-2 space-y-1 text-xs">
        {/* ALL QUESTIONS ROOT ITEM */}
        <div
          onClick={() => onSelect({ level: 'ALL' })}
          className={`flex items-center justify-between px-2.5 py-2 rounded-xl cursor-pointer transition-colors ${isSelected('ALL')
            ? 'bg-brand-500/20 text-brand-300 font-bold border border-brand-500/40'
            : 'text-slate-300 hover:bg-slate-800/60'
            }`}
        >
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-brand-400" />
            <span>All Questions</span>
          </div>
          <Badge variant="slate" className="text-[10px] py-0 px-1.5">
            {tree.reduce((acc, ex) => acc + ex.questions_count, 0)}
          </Badge>
        </div>

        {/* INLINE CREATE MODAL / ROW */}
        {creatingUnder && (
          <form
            onSubmit={handleCreate}
            className="p-2.5 my-1.5 bg-slate-950 border border-brand-500/40 rounded-xl space-y-2 animate-in fade-in"
          >
            <div className="flex items-center justify-between text-[11px] font-semibold text-brand-300">
              <span>
                New {creatingUnder.type.toLowerCase()}{' '}
                {creatingUnder.parentName ? `under ${creatingUnder.parentName}` : ''}
              </span>
              <button
                type="button"
                onClick={() => setCreatingUnder(null)}
                className="text-slate-400 hover:text-slate-200"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            {creatingUnder.type === 'CLASS' ? (
              <div className="space-y-2">
                <input
                  type="text"
                  required
                  autoFocus
                  maxLength={50}
                  placeholder="Enter class name (e.g. Foundation, Class 13)..."
                  value={newItemName}
                  onChange={(e) => {
                    setNewItemName(e.target.value);
                    if (inlineError) setInlineError('');
                  }}
                  className="w-full bg-slate-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-brand-500"
                />
                {availableQuickClasses.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {availableQuickClasses.map((clsName) => (
                      <button
                        key={clsName}
                        type="button"
                        onClick={() => {
                          setNewItemName(clsName);
                          if (inlineError) setInlineError('');
                        }}
                        className="px-2 py-0.5 rounded bg-slate-800 hover:bg-brand-500/20 text-[10px] text-slate-300 hover:text-brand-300 border border-slate-700"
                      >
                        {clsName}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <input
                type="text"
                required
                autoFocus
                placeholder={`Enter ${creatingUnder.type.toLowerCase()} name...`}
                value={newItemName}
                onChange={(e) => setNewItemName(e.target.value)}
                className="w-full bg-slate-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-brand-500"
              />
            )}
            {inlineError && <p className="text-[10px] text-rose-400">{inlineError}</p>}
            <div className="flex justify-end gap-1.5">
              <button
                type="button"
                onClick={() => setCreatingUnder(null)}
                className="px-2 py-1 text-[10px] rounded text-slate-400 hover:text-slate-200"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isSubmitting || !newItemName.trim()}
                className="px-2.5 py-1 text-[10px] font-bold rounded bg-brand-500 hover:bg-brand-600 text-white flex items-center gap-1"
              >
                {isSubmitting ? <Loader2 className="w-3 h-3 animate-spin" /> : <Check className="w-3 h-3" />}
                <span>Save</span>
              </button>
            </div>
          </form>
        )}

        {/* INLINE RENAME FORM */}
        {renamingNode && (
          <form
            onSubmit={handleRenameSubmit}
            className="p-2.5 my-1.5 bg-slate-950 border border-amber-500/40 rounded-xl space-y-2"
          >
            <div className="flex items-center justify-between text-[11px] font-semibold text-amber-300">
              <span>Rename {renamingNode.type.toLowerCase()}</span>
              <button
                type="button"
                onClick={() => {
                  setRenamingNode(null);
                  setInlineError('');
                }}
                className="text-slate-400 hover:text-slate-200"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <input
              type="text"
              required
              autoFocus
              maxLength={renamingNode.type === 'CLASS' ? 50 : 100}
              value={renameValue}
              onChange={(e) => {
                setRenameValue(e.target.value);
                if (inlineError) setInlineError('');
              }}
              className="w-full bg-slate-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-amber-500"
            />
            {inlineError && <p className="text-[10px] text-rose-400">{inlineError}</p>}
            <div className="flex justify-end gap-1.5">
              <button
                type="button"
                onClick={() => {
                  setRenamingNode(null);
                  setInlineError('');
                }}
                className="px-2 py-1 text-[10px] rounded text-slate-400 hover:text-slate-200"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isRenaming || !renameValue.trim()}
                className="px-2.5 py-1 text-[10px] font-bold rounded bg-amber-500 hover:bg-amber-600 text-slate-950 flex items-center gap-1"
              >
                {isRenaming ? <Loader2 className="w-3 h-3 animate-spin" /> : <Check className="w-3 h-3" />}
                <span>Rename</span>
              </button>
            </div>
          </form>
        )}

        {/* CLASS -> SUBJECT -> CHAPTER NODES */}
        {inlineError && !creatingUnder && !renamingNode && (
          <div className="p-2 text-[11px] text-rose-400 bg-rose-500/10 border border-rose-500/30 rounded-lg">
            {inlineError}
          </div>
        )}
        {isLoading ? (
          <div className="p-8 text-center text-slate-500 flex flex-col items-center gap-2">
            <Loader2 className="w-5 h-5 animate-spin text-brand-400" />
            <span className="text-[11px]">Loading library tree...</span>
          </div>
        ) : tree.length === 0 ? (
          <div className="p-6 text-center text-slate-500">
            <p>No classes configured.</p>
          </div>
        ) : (
          tree.map((cls) => {
            const classKey = `class_${cls.id}`;
            const isClassOpen = expanded[classKey] ?? true;
            const classSelected = isSelected('CLASS', cls.id);

            return (
              <div key={cls.id} className="space-y-0.5">
                {/* Class Row */}
                <div
                  className={`flex items-center justify-between px-2 py-1.5 rounded-lg group transition-colors ${classSelected
                    ? 'bg-brand-500/15 text-brand-300 font-bold'
                    : 'text-slate-300 hover:bg-slate-800/40'
                    }`}
                >
                  <div className="flex items-center gap-1.5 flex-1 min-w-0">
                    <button
                      type="button"
                      onClick={() => toggleExpand(classKey)}
                      className="p-0.5 text-slate-400 hover:text-slate-200"
                    >
                      {isClassOpen ? (
                        <ChevronDown className="w-3.5 h-3.5" />
                      ) : (
                        <ChevronRight className="w-3.5 h-3.5" />
                      )}
                    </button>
                    <div
                      onClick={() =>
                        onSelect({
                          level: 'CLASS',
                          id: cls.id,
                          name: cls.name,
                          classId: cls.id,
                        })
                      }
                      className="flex items-center gap-1.5 min-w-0 cursor-pointer flex-1"
                    >
                      <Folder className="w-3.5 h-3.5 text-blue-400 shrink-0" />
                      <span className="min-w-0 break-words leading-snug">{cls.name}</span>
                    </div>
                  </div>

                  <div className="flex items-center gap-0.5 shrink-0">
                    <div className="hidden group-hover:flex items-center gap-0.5">
                      <button
                        type="button"
                        onClick={() => {
                          setCreatingUnder({
                            type: 'SUBJECT',
                            parentId: cls.id,
                            parentName: cls.name,
                          });
                          setNewItemName('');
                          setInlineError('');
                        }}
                        title={`Add Subject under ${cls.name}`}
                        className="text-slate-400 hover:text-slate-200 p-1 rounded hover:bg-slate-800 transition-colors"
                      >
                        <Plus className="w-3 h-3" />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setRenamingNode({
                            type: 'CLASS',
                            id: cls.id,
                            originalName: cls.name,
                            siblingNames: tree.filter((c) => c.id !== cls.id).map((c) => c.name),
                          });
                          setRenameValue(cls.name);
                          setInlineError('');
                        }}
                        title={`Rename ${cls.name}`}
                        className="text-slate-400 hover:text-amber-300 p-1 rounded hover:bg-slate-800 transition-colors"
                      >
                        <Edit2 className="w-3 h-3" />
                      </button>
                      {tree.length > 1 && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setMergeSource(cls);
                            setMergeTargetId('');
                            setMergePreview(null);
                            setMergeError('');
                          }}
                          title={`Merge ${cls.name} into...`}
                          className="text-slate-400 hover:text-indigo-300 p-1 rounded hover:bg-slate-800 transition-colors"
                        >
                          <GitMerge className="w-3 h-3" />
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={(e) => handleDeleteNode(e, 'CLASS', cls.id, cls.name, cls)}
                        disabled={deletingKey === `CLASS_${cls.id}`}
                        title={`Delete ${cls.name}`}
                        className="text-slate-400 hover:text-rose-400 p-1 rounded hover:bg-slate-800 transition-colors"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                    <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-slate-800 text-slate-400 font-mono">
                      {cls.questions_count}
                    </span>
                  </div>
                </div>

                {/* Subjects under Class */}
                {isClassOpen && cls.subjects && (
                  <div className="pl-4 space-y-0.5 border-l border-slate-800/60 ml-3.5">
                    {cls.subjects.map((subj) => {
                      const subjKey = `subj_${subj.id}`;
                      const isSubjOpen = expanded[subjKey] ?? false;
                      const subjSelected = isSelected('SUBJECT', subj.id);

                      return (
                        <div key={subj.id} className="space-y-0.5">
                          {/* Subject Row */}
                          <div
                            className={`flex items-center justify-between px-2 py-1.5 rounded-lg group transition-colors ${subjSelected
                              ? 'bg-brand-500/15 text-brand-300 font-bold'
                              : 'text-slate-300 hover:bg-slate-800/40'
                              }`}
                          >
                            <div className="flex items-center gap-1.5 flex-1 min-w-0">
                              <button
                                type="button"
                                onClick={() => toggleExpand(subjKey)}
                                className="p-0.5 text-slate-400 hover:text-slate-200"
                              >
                                {isSubjOpen ? (
                                  <ChevronDown className="w-3.5 h-3.5" />
                                ) : (
                                  <ChevronRight className="w-3.5 h-3.5" />
                                )}
                              </button>
                              <div
                                onClick={() =>
                                  onSelect({
                                    level: 'SUBJECT',
                                    id: String(subj.id),
                                    name: `${cls.name} · ${subj.name}`,
                                    classId: cls.id,
                                    subjectId: String(subj.id),
                                  })
                                }
                                className="flex items-center gap-1.5 min-w-0 cursor-pointer flex-1"
                              >
                                <BookOpen className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                                <span className="min-w-0 break-words leading-snug">{subj.name}</span>
                              </div>
                            </div>

                            <div className="flex items-center gap-0.5 shrink-0">
                              <div className="hidden group-hover:flex items-center gap-0.5">
                                <button
                                  type="button"
                                  onClick={() => {
                                    setCreatingUnder({
                                      type: 'CHAPTER',
                                      parentId: subj.id,
                                      parentName: `${cls.name} · ${subj.name}`,
                                    });
                                    setNewItemName('');
                                    setInlineError('');
                                  }}
                                  title={`Add Chapter under ${subj.name}`}
                                  className="text-slate-400 hover:text-slate-200 p-1 rounded hover:bg-slate-800 transition-colors"
                                >
                                  <Plus className="w-3 h-3" />
                                </button>
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setRenamingNode({
                                      type: 'SUBJECT',
                                      id: subj.id,
                                      originalName: subj.name,
                                      siblingNames: (cls.subjects || [])
                                        .filter((s) => s.id !== subj.id)
                                        .map((s) => s.name),
                                      classId: cls.id,
                                    });
                                    setRenameValue(subj.name);
                                    setInlineError('');
                                  }}
                                  title={`Rename ${subj.name}`}
                                  className="text-slate-400 hover:text-amber-300 p-1 rounded hover:bg-slate-800 transition-colors"
                                >
                                  <Edit2 className="w-3 h-3" />
                                </button>
                                <button
                                  type="button"
                                  onClick={(e) => handleDeleteNode(e, 'SUBJECT', subj.id, subj.name)}
                                  disabled={deletingKey === `SUBJECT_${subj.id}`}
                                  title={`Delete ${subj.name}`}
                                  className="text-slate-400 hover:text-rose-400 p-1 rounded hover:bg-slate-800 transition-colors"
                                >
                                  <Trash2 className="w-3 h-3" />
                                </button>
                              </div>
                              <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-slate-800 text-slate-400 font-mono">
                                {subj.questions_count}
                              </span>
                            </div>
                          </div>

                          {/* Chapters under Subject */}
                          {isSubjOpen && subj.chapters && (
                            <div className="pl-4 space-y-0.5 border-l border-slate-800/60 ml-3.5">
                              {subj.chapters.map((chap) => {
                                const chapSelected = isSelected('CHAPTER', chap.id);

                                return (
                                  <div
                                    key={chap.id}
                                    onClick={() =>
                                      onSelect({
                                        level: 'CHAPTER',
                                        id: chap.id,
                                        name: `${subj.name} · ${chap.name}`,
                                        classId: cls.id,
                                        subjectId: String(subj.id),
                                        chapterId: chap.id,
                                      })
                                    }
                                    className={`flex items-center justify-between px-2 py-1.5 rounded-lg group cursor-pointer transition-colors ${chapSelected
                                      ? 'bg-brand-500/20 text-brand-300 font-bold border border-brand-500/40'
                                      : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
                                      }`}
                                  >
                                    <span className="min-w-0 break-words leading-snug pr-1">{chap.name}</span>
                                    <div className="flex items-center gap-0.5 shrink-0">
                                      <div className="hidden group-hover:flex items-center gap-0.5">
                                        <button
                                          type="button"
                                          onClick={(e) => {
                                            e.stopPropagation();
                                            setRenamingNode({
                                              type: 'CHAPTER',
                                              id: chap.id,
                                              originalName: chap.name,
                                              siblingNames: (subj.chapters || [])
                                                .filter((ch) => ch.id !== chap.id)
                                                .map((ch) => ch.name),
                                              classId: cls.id,
                                              subjectId: String(subj.id),
                                            });
                                            setRenameValue(chap.name);
                                            setInlineError('');
                                          }}
                                          title={`Rename ${chap.name}`}
                                          className="text-slate-400 hover:text-amber-300 p-0.5 rounded hover:bg-slate-800 transition-colors"
                                        >
                                          <Edit2 className="w-3 h-3" />
                                        </button>
                                        <button
                                          type="button"
                                          onClick={(e) => handleDeleteNode(e, 'CHAPTER', chap.id, chap.name)}
                                          disabled={deletingKey === `CHAPTER_${chap.id}`}
                                          title={`Delete ${chap.name}`}
                                          className="text-slate-400 hover:text-rose-400 p-0.5 rounded hover:bg-slate-800 transition-colors"
                                        >
                                          <Trash2 className="w-3 h-3" />
                                        </button>
                                      </div>
                                      <span className="text-[10px] px-1 py-0.2 rounded bg-slate-800/80 text-slate-500 font-mono shrink-0">
                                        {chap.questions_count}
                                      </span>
                                    </div>
                                  </div>
                                );
                              })}

                              {subj.chapters.length === 0 && (
                                <p className="text-[10px] text-slate-500 py-1 italic pl-2">
                                  No chapters yet.
                                </p>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}

                    {cls.subjects.length === 0 && (
                      <p className="text-[10px] text-slate-500 py-1 italic pl-2">
                        No subjects yet.
                      </p>
                    )}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      {/* SAFE MERGE CLASS MODAL */}
      {mergeSource && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-2xl bg-slate-900 border border-slate-800 p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h4 className="text-sm font-bold text-white flex items-center gap-2">
                <GitMerge className="w-4 h-4 text-indigo-400" />
                <span>Merge &ldquo;{mergeSource.name}&rdquo; into...</span>
              </h4>
              <button
                type="button"
                onClick={() => setMergeSource(null)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-1.5">
              <label className="block text-[11px] font-semibold text-slate-300">
                Target Class
              </label>
              <select
                value={mergeTargetId}
                onChange={(e) => handleFetchMergePreview(mergeSource, e.target.value)}
                className="w-full bg-slate-950 border border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-100 focus:outline-none focus:border-indigo-500"
              >
                <option value="">Select target class...</option>
                {tree
                  .filter((c) => c.id !== mergeSource.id)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.questions_count} Qs)
                    </option>
                  ))}
              </select>
            </div>

            {isLoadingMergePreview && (
              <div className="flex items-center gap-2 text-xs text-slate-400 py-2">
                <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
                <span>Calculating merge preview...</span>
              </div>
            )}

            {mergePreview && (
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-2 text-xs">
                <p className="font-semibold text-slate-200">Items that will move:</p>
                <div className="grid grid-cols-2 gap-1.5 text-[11px] text-slate-300">
                  <span>Subjects: {mergePreview.counts.subjects}</span>
                  <span>Chapters: {mergePreview.counts.chapters}</span>
                  <span>Questions: {mergePreview.counts.questions}</span>
                  <span>Lectures: {mergePreview.counts.lectures}</span>
                  <span>Content Items: {mergePreview.counts.content_items}</span>
                  <span>Tests: {mergePreview.counts.tests}</span>
                  <span>Courses: {mergePreview.counts.courses}</span>
                </div>
                {mergePreview.collisions.length > 0 && (
                  <div className="pt-2 border-t border-slate-800 text-[11px] text-amber-300 space-y-1">
                    <p className="font-semibold">Same-name subjects will be combined:</p>
                    {mergePreview.collisions.map((col, idx) => (
                      <div key={idx}>
                        &bull; {col.source_subject} &rarr; {col.target_subject}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {mergeError && (
              <p className="text-[11px] text-rose-400 bg-rose-500/10 border border-rose-500/30 rounded-lg p-2">
                {mergeError}
              </p>
            )}

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setMergeSource(null)}
                className="px-3 py-1.5 rounded-lg text-xs text-slate-300 hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!mergePreview || isMerging}
                onClick={handleConfirmMerge}
                className="px-3.5 py-1.5 rounded-lg text-xs font-bold bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white flex items-center gap-1.5"
              >
                {isMerging ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <GitMerge className="w-3.5 h-3.5" />}
                <span>Confirm Merge</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
