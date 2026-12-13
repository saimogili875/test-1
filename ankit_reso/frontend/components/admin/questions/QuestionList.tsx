'use client';

import React, { useState } from 'react';
import {
  Edit2,
  Trash2,
  ChevronDown,
  ChevronUp,
  Download,
  HelpCircle,
  Radio,
  CheckSquare,
  Hash,
  Sparkles,
  PlayCircle,
  CheckCircle2,
  MoreHorizontal,
  BookOpen,
  Clock,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { MathText } from '@/components/ui/math-text';
import { QuestionItem } from './types';

interface QuestionListProps {
  questions: QuestionItem[];
  selectedIds: string[];
  onToggleSelect: (id: string) => void;
  onSelectAll: () => void;
  onClearSelection: () => void;
  onEdit: (q: QuestionItem) => void;
  onDelete: (q: QuestionItem) => void;
  onAddToDpp?: (q: QuestionItem) => void;
  onAddToExam?: (q: QuestionItem) => void;
  onBulkDelete: () => void;
  onExport: (format: 'json' | 'csv') => void;
  page: number;
  totalCount: number;
  pageSize: number;
  onPageChange: (newPage: number) => void;
  isLoading: boolean;
}

export const QuestionList: React.FC<QuestionListProps> = ({
  questions,
  selectedIds,
  onToggleSelect,
  onSelectAll,
  onClearSelection,
  onEdit,
  onDelete,
  onAddToDpp,
  onAddToExam,
  onBulkDelete,
  onExport,
  page,
  totalCount,
  pageSize,
  onPageChange,
  isLoading,
}) => {
  const [expandedSolutions, setExpandedSolutions] = useState<Record<string, boolean>>({});
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);

  const toggleSolution = (id: string) => {
    setExpandedSolutions((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const allSelectedOnPage =
    questions.length > 0 && questions.every((q) => selectedIds.includes(q.id));

  const totalPages = Math.ceil(totalCount / pageSize) || 1;

  const renderTypeIcon = (type: QuestionItem['question_type']) => {
    switch (type) {
      case 'SINGLE':
        return <Radio className="w-3 h-3 text-blue-400" />;
      case 'MULTIPLE':
        return <CheckSquare className="w-3 h-3 text-purple-400" />;
      case 'NUMERICAL':
        return <Hash className="w-3 h-3 text-emerald-400" />;
      case 'multi_part_numerical':
        return <Hash className="w-3 h-3 text-cyan-400" />;
      case 'symbolic_numerical':
        return <Hash className="w-3 h-3 text-amber-400" />;
      default:
        return <HelpCircle className="w-3 h-3 text-slate-400" />;
    }
  };

  const renderDifficultyBadge = (diff: QuestionItem['difficulty']) => {
    switch (diff) {
      case 'EASY':
        return (
          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
            Easy
          </span>
        );
      case 'MEDIUM':
        return (
          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-400 border border-amber-500/20">
            Medium
          </span>
        );
      case 'HARD':
        return (
          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-rose-500/10 text-rose-400 border border-rose-500/20">
            Hard
          </span>
        );
      default:
        return null;
    }
  };

  return (
    <div className="space-y-3">
      {/* BULK ACTIONS TOOLBAR */}
      {selectedIds.length > 0 && (
        <div className="p-3 bg-brand-500/10 border border-brand-500/30 rounded-xl flex items-center justify-between gap-3 text-xs text-brand-300 animate-in fade-in">
          <div className="flex items-center gap-2">
            <span className="font-bold">{selectedIds.length} question(s) selected</span>
            <button
              type="button"
              onClick={onClearSelection}
              className="text-slate-400 hover:text-slate-200 underline ml-2"
            >
              Clear
            </button>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onExport('csv')}
              className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 flex items-center gap-1 font-semibold"
            >
              <Download className="w-3 h-3" />
              <span>CSV</span>
            </button>
            <button
              type="button"
              onClick={() => onExport('json')}
              className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 flex items-center gap-1 font-semibold"
            >
              <Download className="w-3 h-3" />
              <span>JSON</span>
            </button>
            <button
              type="button"
              onClick={onBulkDelete}
              className="px-2.5 py-1 rounded-lg bg-rose-600/80 hover:bg-rose-600 text-white flex items-center gap-1 font-semibold"
            >
              <Trash2 className="w-3 h-3" />
              <span>Delete Selected</span>
            </button>
          </div>
        </div>
      )}

      {/* HEADER / SELECT ALL */}
      <div className="flex items-center justify-between px-2 py-1 text-xs text-slate-400">
        <label className="flex items-center gap-2 cursor-pointer hover:text-slate-200">
          <input
            type="checkbox"
            checked={allSelectedOnPage}
            onChange={onSelectAll}
            className="w-4 h-4 rounded border-slate-800 bg-slate-950 text-brand-500"
          />
          <span className="font-medium">Select all on page</span>
        </label>
        <span>
          Showing {questions.length} of {totalCount} questions
        </span>
      </div>

      {/* QUESTIONS LIST */}
      {questions.length === 0 ? (
        <div className="p-12 text-center rounded-2xl bg-slate-900/40 border border-slate-800 text-slate-400">
          <HelpCircle className="w-10 h-10 mx-auto mb-2 opacity-30 text-brand-400" />
          <p className="text-sm font-semibold text-slate-300">No questions found</p>
          <p className="text-xs text-slate-500 mt-1">
            Try adjusting your search filters or tree selection, or click &ldquo;Add Question&rdquo; to create one.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {questions.map((q) => {
            const isSelected = selectedIds.includes(q.id);
            const isSolutionOpen = expandedSolutions[q.id];

            return (
              <div
                key={q.id}
                className={`p-4 rounded-xl border transition-all ${
                  isSelected
                    ? 'bg-brand-500/5 border-brand-500/40 shadow-sm'
                    : 'bg-slate-900/60 border-slate-800 hover:border-slate-700/80'
                }`}
              >
                <div className="flex items-start gap-3">
                  {/* Select Checkbox */}
                  <input
                    type="checkbox"
                    checked={isSelected}
                    onChange={() => onToggleSelect(q.id)}
                    className="w-4 h-4 mt-1 rounded border-slate-800 bg-slate-950 text-brand-500 shrink-0"
                  />

                  {/* Question Content */}
                  <div className="flex-1 min-w-0 space-y-2">
                    {/* Tags row */}
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">
                        {renderTypeIcon(q.question_type)}
                        {q.question_type}
                      </span>

                      {renderDifficultyBadge(q.difficulty)}

                      {(q.subject_label || q.subject_name) && (
                        <span className="text-[11px] text-brand-400 font-semibold">
                          {q.subject_label || q.subject_name}
                        </span>
                      )}

                      {q.chapter_name && (
                        <span className="text-[11px] text-slate-400 font-medium truncate max-w-xs">
                          • {q.chapter_name}
                        </span>
                      )}

                      {q.pyq_meta && (
                        <Badge
                          variant="outline"
                          className="border-amber-500/30 bg-amber-500/10 text-amber-300 text-[10px] gap-1 py-0 px-1.5"
                        >
                          <Sparkles className="w-2.5 h-2.5" />
                          {q.pyq_meta.exam_name || 'PYQ'} {q.pyq_meta.year || ''}{' '}
                          {q.pyq_meta.shift_or_paper ? `(${q.pyq_meta.shift_or_paper})` : ''}
                        </Badge>
                      )}
                    </div>

                    {/* Question text */}
                    <div className="text-sm text-slate-100 font-sans leading-relaxed">
                      <MathText content={q.question_text} imageUrl={q.question_image_url} />
                    </div>

                    {/* Numerical, Multi-Part, Symbolic, or Options preview */}
                    {q.question_type === 'NUMERICAL' ? (
                      <div className="pt-1 text-xs text-slate-300 font-mono flex items-center gap-2">
                        <span className="text-slate-500 font-sans">Answer Range:</span>
                        <span className="px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-300 border border-emerald-500/20 font-bold">
                          {q.numerical_lower_bound !== undefined && q.numerical_lower_bound !== null
                            ? q.numerical_lower_bound
                            : q.options[0]?.option_text || 'N/A'}
                          {q.numerical_upper_bound !== undefined &&
                            q.numerical_upper_bound !== null &&
                            String(q.numerical_upper_bound) !== String(q.numerical_lower_bound) &&
                            ` - ${q.numerical_upper_bound}`}
                        </span>
                      </div>
                    ) : q.question_type === 'multi_part_numerical' ? (
                      <div className="pt-1 text-xs text-slate-300 font-mono flex flex-wrap items-center gap-2">
                        <span className="text-slate-500 font-sans">Multi-Part Answers:</span>
                        {q.multi_part_answers && typeof q.multi_part_answers === 'object' ? (
                          Object.entries(q.multi_part_answers).map(([k, v]) => (
                            <span
                              key={k}
                              className="px-2 py-0.5 rounded bg-cyan-500/10 text-cyan-300 border border-cyan-500/20 font-bold"
                            >
                              {k}: {String(v)}
                            </span>
                          ))
                        ) : (
                          <span className="text-slate-400">N/A</span>
                        )}
                      </div>
                    ) : q.question_type === 'symbolic_numerical' ? (
                      <div className="pt-1 text-xs text-slate-300 flex items-center gap-2">
                        <span className="text-slate-500 font-sans">Symbolic Answer:</span>
                        <span className="px-2 py-0.5 rounded bg-amber-500/10 text-amber-300 border border-amber-500/20 font-semibold">
                          <MathText content={q.symbolic_answer ? `$${q.symbolic_answer}$` : 'N/A'} />
                        </span>
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                        {q.options?.map((opt, oIdx) => {
                          const labelChar = String.fromCharCode(65 + oIdx);
                          return (
                            <div
                              key={opt.id || oIdx}
                              className={`p-2 rounded-lg text-xs flex items-start gap-2 ${
                                opt.is_correct
                                  ? 'bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 font-semibold'
                                  : 'bg-slate-950/60 border border-slate-800/80 text-slate-300'
                              }`}
                            >
                              <span
                                className={`w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-bold shrink-0 mt-0.5 ${
                                  opt.is_correct
                                    ? 'bg-emerald-500 text-white'
                                    : 'bg-slate-800 text-slate-400'
                                }`}
                              >
                                {labelChar}
                              </span>
                              <div className="flex-1 min-w-0">
                                <MathText content={opt.option_text} imageUrl={opt.image_url} />
                              </div>
                              {opt.is_correct && <CheckCircle2 className="w-3.5 h-3.5 ml-auto text-emerald-400 shrink-0 mt-0.5" />}
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {/* Expandable Solution / Derivation */}
                    {(q.solution_text || q.solution_image_url || q.solution_video_url) && (
                      <div className="pt-2">
                        <button
                          type="button"
                          onClick={() => toggleSolution(q.id)}
                          className="text-xs text-brand-400 hover:text-brand-300 flex items-center gap-1 font-semibold"
                        >
                          {isSolutionOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                          <span>{isSolutionOpen ? 'Hide Solution' : 'View Solution & Explanation'}</span>
                        </button>

                        {isSolutionOpen && (
                          <div className="mt-2 p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-2 text-xs">
                            {(q.solution_text || q.solution_image_url) && (
                              <div className="text-slate-300 leading-relaxed">
                                <MathText content={q.solution_text} imageUrl={q.solution_image_url} />
                              </div>
                            )}
                            {q.solution_video_url && (
                              <div className="flex items-center gap-2 pt-1 text-blue-400">
                                <PlayCircle className="w-3.5 h-3.5" />
                                <a
                                  href={q.solution_video_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="underline font-mono truncate"
                                >
                                  {q.solution_video_url}
                                </a>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Direct Delete + "..." Action Menu */}
                  <div className="relative flex items-center gap-1 shrink-0">
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label="Delete question"
                      title="Delete Question"
                      onClick={() => onDelete(q)}
                      className="h-8 w-8 p-0 text-slate-400 hover:text-rose-400 hover:bg-rose-500/10"
                    >
                      <Trash2 className="w-4 h-4" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label="Question actions"
                      onClick={() => setOpenMenuId((prev) => (prev === q.id ? null : q.id))}
                      className="h-8 w-8 p-0 text-slate-300 hover:text-white hover:bg-slate-800"
                    >
                      <MoreHorizontal className="w-4 h-4" />
                    </Button>
                    {openMenuId === q.id && (
                      <div className="absolute right-0 top-9 z-30 w-44 rounded-xl bg-slate-900 border border-slate-700 shadow-2xl py-1 text-xs">
                        {onAddToDpp && (
                          <button
                            type="button"
                            onClick={() => {
                              setOpenMenuId(null);
                              onAddToDpp(q);
                            }}
                            className="w-full px-3 py-2 text-left text-emerald-300 hover:bg-slate-800 flex items-center gap-2 font-medium"
                          >
                            <BookOpen className="w-3.5 h-3.5" /> Add to DPP
                          </button>
                        )}
                        {onAddToExam && (
                          <button
                            type="button"
                            onClick={() => {
                              setOpenMenuId(null);
                              onAddToExam(q);
                            }}
                            className="w-full px-3 py-2 text-left text-brand-300 hover:bg-slate-800 flex items-center gap-2 font-medium"
                          >
                            <Clock className="w-3.5 h-3.5" /> Add to Exam
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            setOpenMenuId(null);
                            onEdit(q);
                          }}
                          className="w-full px-3 py-2 text-left text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                        >
                          <Edit2 className="w-3.5 h-3.5" /> Edit
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setOpenMenuId(null);
                            onDelete(q);
                          }}
                          className="w-full px-3 py-2 text-left text-rose-400 hover:bg-slate-800 flex items-center gap-2"
                        >
                          <Trash2 className="w-3.5 h-3.5" /> Delete
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* PAGINATION BAR */}
      {totalPages > 1 && (
        <div className="pt-4 flex items-center justify-between gap-4 border-t border-slate-800 text-xs text-slate-400">
          <span>
            Page {page} of {totalPages}
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={page <= 1 || isLoading}
              onClick={() => onPageChange(page - 1)}
              className="border-slate-800 text-slate-300 h-8 px-3"
            >
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={page >= totalPages || isLoading}
              onClick={() => onPageChange(page + 1)}
              className="border-slate-800 text-slate-300 h-8 px-3"
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  );
};
