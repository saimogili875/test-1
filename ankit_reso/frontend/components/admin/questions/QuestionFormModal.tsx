'use client';

import React, { useState, useEffect, useRef } from 'react';
import {
  HelpCircle,
  Radio,
  CheckSquare,
  Hash,
  Plus,
  Trash2,
  X,
  Loader2,
  Sparkles,
  Image as ImageIcon,
  Eye,
  Edit3,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { AcademicPicker } from '@/components/admin/AcademicPicker';
import { LocationPickerModal } from '@/components/admin/LocationPickerModal';
import { MathText } from '@/components/ui/math-text';
import { apiClient } from '@/lib/api-client';
import { QuestionItem, QuestionOptionData, TreeSelection } from './types';

interface QuestionFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSave: (payload: Partial<QuestionItem>) => Promise<void>;
  editingQuestion: QuestionItem | null;
  treeSelection: TreeSelection;
  initialLocation?: { subjectId?: string; chapterId?: string; label?: string } | null;
  defaultType: 'SINGLE' | 'MULTIPLE' | 'NUMERICAL' | 'multi_part_numerical' | 'symbolic_numerical';
  exams: Array<{ id: string; name: string }>;
  isSaving: boolean;
}

export const QuestionFormModal: React.FC<QuestionFormModalProps> = ({
  isOpen,
  onClose,
  onSave,
  editingQuestion,
  treeSelection,
  initialLocation,
  defaultType,
  exams,
  isSaving,
}) => {
  // Form fields
  const [subjectId, setSubjectId] = useState<string | undefined>(undefined);
  const [chapterId, setChapterId] = useState<string | undefined>(undefined);
  const [pickedLabel, setPickedLabel] = useState<string>('');
  const [isLocationModalOpen, setIsLocationModalOpen] = useState(false);
  const [questionType, setQuestionType] = useState<'SINGLE' | 'MULTIPLE' | 'NUMERICAL' | 'multi_part_numerical' | 'symbolic_numerical'>('SINGLE');
  const [difficulty, setDifficulty] = useState<'EASY' | 'MEDIUM' | 'HARD'>('MEDIUM');
  const [questionText, setQuestionText] = useState('');
  const [questionImageUrl, setQuestionImageUrl] = useState('');
  const [questionImageAsset, setQuestionImageAsset] = useState<string | null>(null);
  const [solutionText, setSolutionText] = useState('');
  const [solutionImageUrl, setSolutionImageUrl] = useState('');
  const [solutionImageAsset, setSolutionImageAsset] = useState<string | null>(null);
  const [solutionVideoUrl, setSolutionVideoUrl] = useState('');

  // Active view tab in modal: Form editing vs Live KaTeX Math & Image preview
  const [activeTab, setActiveTab] = useState<'EDIT' | 'PREVIEW'>('EDIT');
  const [uploadingTarget, setUploadingTarget] = useState<string | null>(null);

  const questionFileInputRef = useRef<HTMLInputElement>(null);
  const solutionFileInputRef = useRef<HTMLInputElement>(null);

  // Numerical bounds
  const [numericalLower, setNumericalLower] = useState<string>('');
  const [numericalUpper, setNumericalUpper] = useState<string>('');

  // Multi-part numerical & symbolic numerical
  const [multiPartRows, setMultiPartRows] = useState<Array<{ label: string; value: string }>>([
    { label: 'part_1', value: '' },
    { label: 'part_2', value: '' },
  ]);
  const [symbolicAnswer, setSymbolicAnswer] = useState<string>('');

  // MCQ Options
  const [options, setOptions] = useState<QuestionOptionData[]>([
    { option_text: '', is_correct: false, image_url: '' },
    { option_text: '', is_correct: false, image_url: '' },
    { option_text: '', is_correct: false, image_url: '' },
    { option_text: '', is_correct: false, image_url: '' },
  ]);

  // PYQ Meta
  const [isPyq, setIsPyq] = useState(false);
  const [pyqExam, setPyqExam] = useState('');
  const [pyqYear, setPyqYear] = useState<number>(new Date().getFullYear());
  const [pyqShift, setPyqShift] = useState('');

  const [formError, setFormError] = useState('');

  const handleUploadImage = async (file: File, target: 'question' | 'solution' | number) => {
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      setFormError('Please select a valid image file (JPG, PNG, or WebP).');
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      setFormError('Image size exceeds maximum allowed size of 5 MB.');
      return;
    }

    const targetKey = typeof target === 'number' ? `option-${target}` : target;
    setUploadingTarget(targetKey);
    setFormError('');

    try {
      const formData = new FormData();
      formData.append('file', file);
      const res = await apiClient.post<{ image_url: string; asset_id?: string; public_url?: string }>(
        '/admin-panel/questions/upload-image/',
        formData
      );
      const finalUrl = res.image_url || res.public_url || '';

      if (target === 'question') {
        setQuestionImageUrl(finalUrl);
        setQuestionImageAsset(res.asset_id || null);
      } else if (target === 'solution') {
        setSolutionImageUrl(finalUrl);
        setSolutionImageAsset(res.asset_id || null);
      } else {
        setOptions((prev) =>
          prev.map((opt, idx) =>
            idx === target
              ? { ...opt, image_url: finalUrl, option_image: res.asset_id || null }
              : opt
          )
        );
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Image upload failed.';
      setFormError(msg);
    } finally {
      setUploadingTarget(null);
    }
  };

  useEffect(() => {
    if (editingQuestion) {
      setSubjectId(editingQuestion.subject || editingQuestion.subject_id);
      setChapterId(editingQuestion.chapter || undefined);
      setQuestionType(editingQuestion.question_type);
      setDifficulty(editingQuestion.difficulty);
      setQuestionText(editingQuestion.question_text || '');
      setQuestionImageUrl(editingQuestion.question_image_url || '');
      setQuestionImageAsset(editingQuestion.question_image || null);
      setSolutionText(editingQuestion.solution_text || '');
      setSolutionImageUrl(editingQuestion.solution_image_url || '');
      setSolutionImageAsset(editingQuestion.solution_image || null);
      setSolutionVideoUrl(editingQuestion.solution_video_url || '');
      setNumericalLower(
        editingQuestion.numerical_lower_bound !== undefined && editingQuestion.numerical_lower_bound !== null
          ? String(editingQuestion.numerical_lower_bound)
          : ''
      );
      setNumericalUpper(
        editingQuestion.numerical_upper_bound !== undefined && editingQuestion.numerical_upper_bound !== null
          ? String(editingQuestion.numerical_upper_bound)
          : ''
      );
      if (editingQuestion.multi_part_answers && typeof editingQuestion.multi_part_answers === 'object') {
        const entries = Array.isArray(editingQuestion.multi_part_answers)
          ? editingQuestion.multi_part_answers.map((v, i) => ({ label: `part_${i + 1}`, value: String(v) }))
          : Object.entries(editingQuestion.multi_part_answers).map(([k, v]) => ({ label: k, value: String(v) }));
        setMultiPartRows(entries.length > 0 ? entries : [{ label: 'part_1', value: '' }, { label: 'part_2', value: '' }]);
      } else {
        setMultiPartRows([{ label: 'part_1', value: '' }, { label: 'part_2', value: '' }]);
      }
      setSymbolicAnswer(editingQuestion.symbolic_answer || '');

      if (editingQuestion.options && editingQuestion.options.length > 0) {
        setOptions(editingQuestion.options.map((o) => ({ ...o })));
      } else {
        setOptions([
          { option_text: '', is_correct: false, image_url: '' },
          { option_text: '', is_correct: false, image_url: '' },
          { option_text: '', is_correct: false, image_url: '' },
          { option_text: '', is_correct: false, image_url: '' },
        ]);
      }

      if (editingQuestion.pyq_meta) {
        setIsPyq(true);
        setPyqExam(editingQuestion.pyq_meta.exam || '');
        setPyqYear(editingQuestion.pyq_meta.year || new Date().getFullYear());
        setPyqShift(editingQuestion.pyq_meta.shift_or_paper || '');
      } else {
        setIsPyq(false);
        setPyqExam(exams.length > 0 ? exams[0].id : '');
        setPyqYear(new Date().getFullYear());
        setPyqShift('');
      }
    } else {
      // Pre-fill from LocationPickerModal, tree selection, and defaultType
      setSubjectId(initialLocation?.subjectId ?? treeSelection.subjectId);
      setChapterId(initialLocation?.chapterId ?? treeSelection.chapterId);
      setPickedLabel(initialLocation?.label || '');
      setQuestionType(defaultType);
      setDifficulty('MEDIUM');
      setQuestionText('');
      setQuestionImageUrl('');
      setQuestionImageAsset(null);
      setSolutionText('');
      setSolutionImageUrl('');
      setSolutionImageAsset(null);
      setSolutionVideoUrl('');
      setActiveTab('EDIT');
      setNumericalLower('');
      setNumericalUpper('');
      setMultiPartRows([
        { label: 'part_1', value: '' },
        { label: 'part_2', value: '' },
      ]);
      setSymbolicAnswer('');
      setOptions([
        { option_text: '', is_correct: false, image_url: '' },
        { option_text: '', is_correct: false, image_url: '' },
        { option_text: '', is_correct: false, image_url: '' },
        { option_text: '', is_correct: false, image_url: '' },
      ]);
      setIsPyq(false);
      setPyqExam(exams.length > 0 ? exams[0].id : '');
      setPyqYear(new Date().getFullYear());
      setPyqShift('');
    }
    setFormError('');
  }, [editingQuestion, treeSelection, initialLocation, defaultType, exams]);

  const handleOptionChange = (index: number, text: string) => {
    setOptions((prev) => {
      const next = [...prev];
      next[index] = { ...next[index], option_text: text };
      return next;
    });
  };

  const handleSingleSelect = (index: number) => {
    setOptions((prev) =>
      prev.map((opt, i) => ({
        ...opt,
        is_correct: i === index,
      }))
    );
  };

  const handleMultipleToggle = (index: number) => {
    setOptions((prev) => {
      const next = [...prev];
      next[index] = { ...next[index], is_correct: !next[index].is_correct };
      return next;
    });
  };

  const addOption = () => {
    setOptions((prev) => [...prev, { option_text: '', is_correct: false }]);
  };

  const removeOption = (index: number) => {
    if (options.length <= 2) {
      setFormError('MCQ questions require at least 2 options.');
      return;
    }
    setOptions((prev) => prev.filter((_, i) => i !== index));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError('');

    if (!questionText.trim()) {
      setFormError('Question text cannot be empty.');
      return;
    }

    if (!chapterId) {
      setFormError('Please select a Chapter for this question using the Academic Picker.');
      return;
    }

    // Type-specific validations
    if (questionType === 'SINGLE') {
      const validOpts = options.filter((o) => o.option_text.trim() || o.image_url);
      if (validOpts.length < 2) {
        setFormError('Single Choice questions require at least 2 valid options (text or image).');
        return;
      }
      const correctOpts = validOpts.filter((o) => o.is_correct);
      if (correctOpts.length !== 1) {
        setFormError('Please select exactly one correct option.');
        return;
      }
    } else if (questionType === 'MULTIPLE') {
      const validOpts = options.filter((o) => o.option_text.trim() || o.image_url);
      if (validOpts.length < 2) {
        setFormError('Multiple Choice questions require at least 2 valid options (text or image).');
        return;
      }
      const correctOpts = validOpts.filter((o) => o.is_correct);
      if (correctOpts.length < 1) {
        setFormError('Please select at least one correct option for Multiple Choice.');
        return;
      }
    } else if (questionType === 'NUMERICAL') {
      if (!numericalLower.trim()) {
        setFormError('Numerical answer lower bound is required.');
        return;
      }
      const lower = parseFloat(numericalLower);
      const upper = numericalUpper.trim() ? parseFloat(numericalUpper) : lower;
      if (isNaN(lower) || isNaN(upper)) {
        setFormError('Please enter valid numeric values for numerical answers.');
        return;
      }
      if (upper < lower) {
        setFormError('Upper bound must be greater than or equal to lower bound.');
        return;
      }
    } else if (questionType === 'multi_part_numerical') {
      const filled = multiPartRows.filter((r) => r.label.trim() && r.value.trim());
      if (filled.length === 0) {
        setFormError('Please enter at least one part label and numeric answer.');
        return;
      }
      for (const r of filled) {
        if (isNaN(Number(r.value.trim()))) {
          setFormError(`Part "${r.label}" must have a valid numeric value.`);
          return;
        }
      }
    } else if (questionType === 'symbolic_numerical') {
      if (!symbolicAnswer.trim()) {
        setFormError('Symbolic answer expression is required.');
        return;
      }
    }

    const payload: Record<string, unknown> = {
      subject: subjectId || null,
      chapter: chapterId || null,
      question_type: questionType,
      difficulty,
      question_text: questionText.trim(),
      question_image_url: questionImageUrl.trim(),
      question_image: questionImageAsset || null,
      solution_text: solutionText.trim(),
      solution_image_url: solutionImageUrl.trim(),
      solution_image: solutionImageAsset || null,
      solution_video_url: solutionVideoUrl.trim() || null,
    };

    if (questionType === 'NUMERICAL') {
      const lower = parseFloat(numericalLower);
      const upper = numericalUpper.trim() ? parseFloat(numericalUpper) : lower;
      payload.numerical_lower_bound = lower;
      payload.numerical_upper_bound = upper;
      payload.multi_part_answers = null;
      payload.symbolic_answer = '';
      payload.options = [
        {
          option_text: numericalUpper.trim() && numericalUpper !== numericalLower ? `${lower} - ${upper}` : `${lower}`,
          is_correct: true,
        },
      ];
    } else if (questionType === 'multi_part_numerical') {
      const mpObj: Record<string, number> = {};
      for (const r of multiPartRows) {
        if (r.label.trim() && r.value.trim()) {
          mpObj[r.label.trim()] = Number(r.value.trim());
        }
      }
      payload.numerical_lower_bound = null;
      payload.numerical_upper_bound = null;
      payload.multi_part_answers = mpObj;
      payload.symbolic_answer = '';
      payload.options = [];
    } else if (questionType === 'symbolic_numerical') {
      payload.numerical_lower_bound = null;
      payload.numerical_upper_bound = null;
      payload.multi_part_answers = null;
      payload.symbolic_answer = symbolicAnswer.trim();
      payload.options = [];
    } else {
      payload.numerical_lower_bound = null;
      payload.numerical_upper_bound = null;
      payload.multi_part_answers = null;
      payload.symbolic_answer = '';
      payload.options = options
        .filter((o) => o.option_text.trim() || o.image_url)
        .map((o) => ({
          option_text: o.option_text.trim(),
          image_url: o.image_url?.trim() || '',
          option_image: o.option_image || null,
          is_correct: o.is_correct,
        }));
    }

    if (isPyq) {
      if (!pyqExam) {
        setFormError('Please select a PYQ Exam.');
        return;
      }
      if (!pyqYear || Number.isNaN(Number(pyqYear))) {
        setFormError('Please enter a valid PYQ Year.');
        return;
      }
      payload.pyq_exam = pyqExam;
      payload.pyq_year = pyqYear;
      payload.pyq_shift_or_paper = pyqShift.trim();
    } else {
      payload.pyq_exam = null;
    }

    try {
      await onSave(payload as Partial<QuestionItem>);
      onClose();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to save question.';
      setFormError(msg);
    }
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4 overflow-y-auto">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-3xl max-h-[92vh] flex flex-col shadow-2xl animate-in fade-in-50">
        {/* Header */}
        <div className="p-5 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <HelpCircle className="w-5 h-5 text-brand-400" />
            <h2 className="text-base sm:text-lg font-bold text-slate-100">
              {editingQuestion ? 'Edit Question' : 'Create New Question'}
            </h2>
          </div>

          <div className="flex items-center gap-3">
            {/* Tab switch between Edit and Live KaTeX Preview */}
            <div className="flex items-center gap-1 bg-slate-950 p-1 rounded-xl border border-slate-800">
              <button
                type="button"
                onClick={() => setActiveTab('EDIT')}
                className={`px-3 py-1 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors ${
                  activeTab === 'EDIT'
                    ? 'bg-brand-600 text-white shadow-sm'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <Edit3 className="w-3.5 h-3.5" />
                <span>Edit</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('PREVIEW')}
                className={`px-3 py-1 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors ${
                  activeTab === 'PREVIEW'
                    ? 'bg-brand-600 text-white shadow-sm'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <Eye className="w-3.5 h-3.5" />
                <span>Preview Math & Images</span>
              </button>
            </div>

            <button onClick={onClose} className="text-slate-400 hover:text-slate-200 p-1">
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSubmit} className="p-5 overflow-y-auto space-y-4 flex-1">
          {formError && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
              {formError}
            </div>
          )}

          {activeTab === 'PREVIEW' ? (
            /* Live KaTeX Math & Image Preview Tab */
            <div className="space-y-4">
              <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-2">
                <span className="text-[11px] font-bold text-brand-400 uppercase tracking-wider block">
                  Question Statement Preview
                </span>
                <div className="text-sm text-slate-100 leading-relaxed font-sans bg-slate-900/60 p-3.5 rounded-lg border border-slate-800/80">
                  <MathText
                    content={questionText || 'Enter question statement above to preview with LaTeX formatting...'}
                    imageUrl={questionImageUrl}
                  />
                </div>
              </div>

              {questionType === 'NUMERICAL' ? (
                <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-1.5">
                  <span className="text-[11px] font-bold text-emerald-400 uppercase tracking-wider block">
                    Numerical Range
                  </span>
                  <div className="text-xs font-mono text-emerald-300 bg-slate-900/60 p-3 rounded-lg border border-slate-800/80">
                    Range: {numericalLower || '0'} {numericalUpper && numericalUpper !== numericalLower ? `to ${numericalUpper}` : ''}
                  </div>
                </div>
              ) : questionType === 'multi_part_numerical' ? (
                <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-1.5">
                  <span className="text-[11px] font-bold text-cyan-400 uppercase tracking-wider block">
                    Multi-Part Numerical Answers
                  </span>
                  <div className="flex flex-wrap gap-2">
                    {multiPartRows.map((r, idx) => (
                      <div key={idx} className="text-xs font-mono text-cyan-300 bg-slate-900/60 px-3 py-2 rounded-lg border border-slate-800/80">
                        {r.label || `part_${idx + 1}`}: {r.value || '—'}
                      </div>
                    ))}
                  </div>
                </div>
              ) : questionType === 'symbolic_numerical' ? (
                <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-1.5">
                  <span className="text-[11px] font-bold text-amber-400 uppercase tracking-wider block">
                    Symbolic Numerical Answer
                  </span>
                  <div className="text-sm text-amber-300 bg-slate-900/60 p-3 rounded-lg border border-slate-800/80">
                    <MathText content={symbolicAnswer ? `$${symbolicAnswer}$` : 'Not set'} />
                  </div>
                </div>
              ) : (
                <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-2.5">
                  <span className="text-[11px] font-bold text-slate-400 uppercase tracking-wider block">
                    Answer Options Preview
                  </span>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {options.map((opt, idx) => {
                      const letter = String.fromCharCode(65 + idx);
                      return (
                        <div
                          key={idx}
                          className={`p-3 rounded-xl border flex items-start gap-2.5 ${
                            opt.is_correct
                              ? 'bg-emerald-500/10 border-emerald-500/40 text-emerald-200'
                              : 'bg-slate-900/60 border-slate-800 text-slate-200'
                          }`}
                        >
                          <span
                            className={`w-5 h-5 rounded-full flex items-center justify-center font-bold text-[11px] shrink-0 ${
                              opt.is_correct ? 'bg-emerald-600 text-white' : 'bg-slate-800 text-slate-400'
                            }`}
                          >
                            {letter}
                          </span>
                          <div className="flex-1 min-w-0 text-xs">
                            <MathText
                              content={opt.option_text || `Option ${letter}`}
                              imageUrl={opt.image_url}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {(solutionText || solutionImageUrl || solutionVideoUrl) && (
                <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-2">
                  <span className="text-[11px] font-bold text-brand-400 uppercase tracking-wider block">
                    Verified Solution Preview
                  </span>
                  <div className="text-xs text-slate-200 leading-relaxed font-sans bg-slate-900/60 p-3.5 rounded-lg border border-slate-800/80 space-y-2">
                    <MathText
                      content={solutionText || 'No solution text specified.'}
                      imageUrl={solutionImageUrl}
                    />
                    {solutionVideoUrl && (
                      <p className="text-[11px] text-brand-400 font-mono mt-1">
                        Video solution link: {solutionVideoUrl}
                      </p>
                    )}
                  </div>
                </div>
              )}
            </div>
          ) : (
            /* Form Edit Tab */
            <>
              {/* Academic Scope Picker */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <label className="block text-xs font-semibold text-slate-300">
                    Syllabus Location (Subject & Chapter) *
                  </label>
                  <button
                    type="button"
                    onClick={() => setIsLocationModalOpen(true)}
                    className="text-xs text-brand-400 hover:underline font-semibold"
                  >
                    Browse Course Tree Picker
                  </button>
                </div>
                {pickedLabel && (
                  <p className="text-[11px] text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 px-2.5 py-1 rounded-lg">
                    Selected: {pickedLabel}
                  </p>
                )}
                <AcademicPicker
                  size="sm"
                  subjectId={subjectId}
                  chapterId={chapterId}
                  onChange={({ subjectId: sId, chapterId: cId }) => {
                    setSubjectId(sId);
                    setChapterId(cId);
                  }}
                />
              </div>

              {/* Type & Difficulty Row */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                    Question Type *
                  </label>
                  <div className="grid grid-cols-3 gap-2">
                    <button
                      type="button"
                      onClick={() => setQuestionType('SINGLE')}
                      className={`py-2 px-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1 transition-all ${
                        questionType === 'SINGLE'
                          ? 'bg-blue-600 text-white shadow-md shadow-blue-600/30'
                          : 'bg-slate-950 text-slate-400 border border-slate-800 hover:text-slate-200'
                      }`}
                    >
                      <Radio className="w-3.5 h-3.5" />
                      <span>Single</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setQuestionType('MULTIPLE')}
                      className={`py-2 px-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1 transition-all ${
                        questionType === 'MULTIPLE'
                          ? 'bg-purple-600 text-white shadow-md shadow-purple-600/30'
                          : 'bg-slate-950 text-slate-400 border border-slate-800 hover:text-slate-200'
                      }`}
                    >
                      <CheckSquare className="w-3.5 h-3.5" />
                      <span>Multiple</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setQuestionType('NUMERICAL')}
                      className={`py-2 px-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1 transition-all ${
                        questionType === 'NUMERICAL'
                          ? 'bg-emerald-600 text-white shadow-md shadow-emerald-600/30'
                          : 'bg-slate-950 text-slate-400 border border-slate-800 hover:text-slate-200'
                      }`}
                    >
                      <Hash className="w-3.5 h-3.5" />
                      <span>Numerical</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setQuestionType('multi_part_numerical')}
                      className={`py-2 px-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1 transition-all ${
                        questionType === 'multi_part_numerical'
                          ? 'bg-cyan-600 text-white shadow-md shadow-cyan-600/30'
                          : 'bg-slate-950 text-slate-400 border border-slate-800 hover:text-slate-200'
                      }`}
                    >
                      <Hash className="w-3.5 h-3.5" />
                      <span>Multi-Part</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setQuestionType('symbolic_numerical')}
                      className={`py-2 px-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1 transition-all ${
                        questionType === 'symbolic_numerical'
                          ? 'bg-amber-600 text-white shadow-md shadow-amber-600/30'
                          : 'bg-slate-950 text-slate-400 border border-slate-800 hover:text-slate-200'
                      }`}
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      <span>Symbolic</span>
                    </button>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                    Difficulty Level *
                  </label>
                  <select
                    value={difficulty}
                    onChange={(e) => setDifficulty(e.target.value as 'EASY' | 'MEDIUM' | 'HARD')}
                    className="w-full bg-slate-950 border border-slate-800 rounded-xl p-2.5 text-xs text-slate-100 focus:outline-none focus:border-brand-500"
                  >
                    <option value="EASY">Easy</option>
                    <option value="MEDIUM">Medium (Standard JEE)</option>
                    <option value="HARD">Hard (Advanced Level)</option>
                  </select>
                </div>
              </div>

              {/* Question Text */}
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label className="text-xs font-semibold text-slate-300">
                    Question Text *{' '}
                    <span className="text-[11px] text-slate-500 font-normal">
                      (supports $inline$ and $$block$$ math)
                    </span>
                  </label>
                  <div className="flex items-center gap-2">
                    <input
                      type="file"
                      ref={questionFileInputRef}
                      className="hidden"
                      accept="image/jpeg,image/png,image/webp"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) handleUploadImage(f, 'question');
                        e.target.value = '';
                      }}
                    />
                    <button
                      type="button"
                      onClick={() => questionFileInputRef.current?.click()}
                      disabled={uploadingTarget === 'question'}
                      className="text-xs text-brand-400 hover:text-brand-300 flex items-center gap-1 font-semibold"
                    >
                      {uploadingTarget === 'question' ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin text-brand-400" />
                      ) : (
                        <ImageIcon className="w-3.5 h-3.5" />
                      )}
                      <span>{questionImageUrl ? 'Change Problem Image' : 'Attach Problem Image'}</span>
                    </button>
                  </div>
                </div>

                <textarea
                  required
                  rows={4}
                  value={questionText}
                  onChange={(e) => setQuestionText(e.target.value)}
                  placeholder="Enter question problem statement... (supports LaTeX math formatting like $x^2 + y^2 = r^2$)"
                  className="w-full bg-slate-950 border border-slate-800 rounded-xl p-3 text-sm text-slate-100 focus:outline-none focus:border-brand-500 font-sans leading-relaxed"
                />

                {questionImageUrl && (
                  <div className="mt-2 p-2 bg-slate-950 border border-slate-800 rounded-xl flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <img
                        src={questionImageUrl}
                        alt="Question Diagram"
                        className="w-14 h-14 rounded-lg object-contain bg-slate-900 border border-slate-700/60 p-0.5"
                      />
                      <div className="text-xs min-w-0">
                        <p className="text-slate-200 font-medium truncate max-w-xs">{questionImageUrl.split('/').pop()}</p>
                        <p className="text-emerald-400 text-[11px]">Problem diagram attached</p>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setQuestionImageUrl('');
                        setQuestionImageAsset(null);
                      }}
                      className="text-slate-400 hover:text-rose-400 p-1 text-xs"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                )}
              </div>

              {/* Type-Specific Answer Inputs */}
              {questionType === 'NUMERICAL' ? (
                <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
                  <div className="flex items-center gap-2">
                    <Hash className="w-4 h-4 text-emerald-400" />
                    <h4 className="text-xs font-bold text-slate-200">Numerical Answer Range</h4>
                  </div>
                  <p className="text-[11px] text-slate-400">
                    For integer or single-number answers, enter the exact value in Lower Bound (Upper Bound will match automatically).
                    For range answers with tolerance, specify distinct lower and upper limits.
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                        Lower Bound / Exact Answer *
                      </label>
                      <input
                        type="number"
                        step="any"
                        required
                        value={numericalLower}
                        onChange={(e) => {
                          const val = e.target.value;
                          setNumericalLower(val);
                          if (!numericalUpper || numericalUpper === numericalLower) {
                            setNumericalUpper(val);
                          }
                        }}
                        placeholder="e.g. 4.5 or 12"
                        className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2.5 text-sm font-mono text-slate-100 focus:outline-none focus:border-brand-500"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                        Upper Bound (Optional range ceiling)
                      </label>
                      <input
                        type="number"
                        step="any"
                        value={numericalUpper}
                        onChange={(e) => setNumericalUpper(e.target.value)}
                        placeholder="e.g. 4.5 or 12"
                        className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2.5 text-sm font-mono text-slate-100 focus:outline-none focus:border-brand-500"
                      />
                    </div>
                  </div>
                </div>
              ) : questionType === 'multi_part_numerical' ? (
                <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Hash className="w-4 h-4 text-cyan-400" />
                      <h4 className="text-xs font-bold text-slate-200">Multi-Part Numerical Answers</h4>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        setMultiPartRows((prev) => [
                          ...prev,
                          { label: `part_${prev.length + 1}`, value: '' },
                        ])
                      }
                      className="text-xs text-cyan-400 hover:text-cyan-300 flex items-center gap-1 font-semibold"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Add Part</span>
                    </button>
                  </div>
                  <div className="space-y-2">
                    {multiPartRows.map((row, idx) => (
                      <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                        <input
                          type="text"
                          value={row.label}
                          onChange={(e) =>
                            setMultiPartRows((prev) =>
                              prev.map((r, i) => (i === idx ? { ...r, label: e.target.value } : r))
                            )
                          }
                          placeholder={`part_${idx + 1}`}
                          className="col-span-5 bg-slate-900 border border-slate-800 rounded-lg p-2 text-xs font-mono text-slate-100 focus:outline-none focus:border-cyan-500"
                        />
                        <input
                          type="number"
                          step="any"
                          value={row.value}
                          onChange={(e) =>
                            setMultiPartRows((prev) =>
                              prev.map((r, i) => (i === idx ? { ...r, value: e.target.value } : r))
                            )
                          }
                          placeholder="Numeric value"
                          className="col-span-6 bg-slate-900 border border-slate-800 rounded-lg p-2 text-xs font-mono text-slate-100 focus:outline-none focus:border-cyan-500"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            setMultiPartRows((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== idx) : prev))
                          }
                          className="col-span-1 text-slate-500 hover:text-rose-400 flex justify-center"
                          title="Remove part"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              ) : questionType === 'symbolic_numerical' ? (
                <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
                  <div className="flex items-center gap-2">
                    <Sparkles className="w-4 h-4 text-amber-400" />
                    <h4 className="text-xs font-bold text-slate-200">Symbolic Numerical Answer (LaTeX)</h4>
                  </div>
                  <input
                    type="text"
                    value={symbolicAnswer}
                    onChange={(e) => setSymbolicAnswer(e.target.value)}
                    placeholder="e.g. \frac{52!}{(13!)^4\times4!}"
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2.5 text-sm font-mono text-slate-100 focus:outline-none focus:border-amber-500"
                  />
                  {symbolicAnswer.trim() && (
                    <div className="p-2.5 rounded-lg bg-slate-900/60 border border-slate-800 text-xs text-amber-300">
                      Preview: <MathText content={`$${symbolicAnswer}$`} />
                    </div>
                  )}
                </div>
              ) : (
                <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      {questionType === 'SINGLE' ? (
                        <Radio className="w-4 h-4 text-blue-400" />
                      ) : (
                        <CheckSquare className="w-4 h-4 text-purple-400" />
                      )}
                      <h4 className="text-xs font-bold text-slate-200">
                        {questionType === 'SINGLE'
                          ? 'Answer Options (Select the 1 correct answer via radio)'
                          : 'Answer Options (Select all correct answers via checkboxes)'}
                      </h4>
                    </div>
                    <button
                      type="button"
                      onClick={addOption}
                      className="text-xs text-brand-400 hover:text-brand-300 flex items-center gap-1 font-semibold"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Add Option</span>
                    </button>
                  </div>

                  <div className="space-y-2.5">
                    {options.map((opt, idx) => {
                      const labelChar = String.fromCharCode(65 + idx); // A, B, C, D...
                      return (
                        <div
                          key={idx}
                          className={`flex items-center gap-2.5 p-2 rounded-xl border transition-colors ${
                            opt.is_correct
                              ? 'bg-brand-500/10 border-brand-500/40'
                              : 'bg-slate-900/80 border-slate-800'
                          }`}
                        >
                          {/* Selection selector */}
                          {questionType === 'SINGLE' ? (
                            <button
                              type="button"
                              onClick={() => handleSingleSelect(idx)}
                              className={`w-6 h-6 rounded-full flex items-center justify-center font-bold text-xs shrink-0 transition-colors ${
                                opt.is_correct
                                  ? 'bg-blue-600 text-white'
                                  : 'bg-slate-800 text-slate-400 hover:bg-slate-700'
                              }`}
                            >
                              {labelChar}
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => handleMultipleToggle(idx)}
                              className={`w-6 h-6 rounded-md flex items-center justify-center font-bold text-xs shrink-0 transition-colors ${
                                opt.is_correct
                                  ? 'bg-purple-600 text-white'
                                  : 'bg-slate-800 text-slate-400 hover:bg-slate-700'
                              }`}
                            >
                              {labelChar}
                            </button>
                          )}

                          <input
                            type="text"
                            value={opt.option_text}
                            onChange={(e) => handleOptionChange(idx, e.target.value)}
                            placeholder={`Option ${labelChar} text (supports $...$ math)...`}
                            className="flex-1 bg-transparent border-0 text-xs text-slate-100 focus:outline-none"
                          />

                          {/* Option Image Attachment Button */}
                          <label className="cursor-pointer text-slate-400 hover:text-brand-400 p-1 shrink-0" title="Attach option image">
                            <input
                              type="file"
                              className="hidden"
                              accept="image/jpeg,image/png,image/webp"
                              onChange={(e) => {
                                const f = e.target.files?.[0];
                                if (f) handleUploadImage(f, idx);
                                e.target.value = '';
                              }}
                            />
                            {uploadingTarget === `option-${idx}` ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin text-brand-400" />
                            ) : (
                              <ImageIcon className={`w-3.5 h-3.5 ${opt.image_url ? 'text-brand-400' : ''}`} />
                            )}
                          </label>

                          {opt.image_url && (
                            <div className="relative group shrink-0">
                              <img
                                src={opt.image_url}
                                alt={`Option ${labelChar}`}
                                className="w-7 h-7 rounded object-contain border border-brand-500/40 bg-slate-950 p-0.5"
                              />
                              <button
                                type="button"
                                onClick={() => {
                                  setOptions((prev) =>
                                    prev.map((o, i) => (i === idx ? { ...o, image_url: '', option_image: null } : o))
                                  );
                                }}
                                className="absolute -top-1.5 -right-1.5 w-4 h-4 rounded-full bg-rose-600 text-white flex items-center justify-center text-[10px]"
                              >
                                ×
                              </button>
                            </div>
                          )}

                          {options.length > 2 && (
                            <button
                              type="button"
                              onClick={() => removeOption(idx)}
                              className="text-slate-500 hover:text-rose-400 p-1"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Solution & Video Explanation */}
              <div className="space-y-3 pt-1">
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="block text-xs font-semibold text-slate-300">
                      Step-by-step Solution Text (Optional)
                    </label>
                    <div className="flex items-center gap-2">
                      <input
                        type="file"
                        ref={solutionFileInputRef}
                        className="hidden"
                        accept="image/jpeg,image/png,image/webp"
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) handleUploadImage(f, 'solution');
                          e.target.value = '';
                        }}
                      />
                      <button
                        type="button"
                        onClick={() => solutionFileInputRef.current?.click()}
                        disabled={uploadingTarget === 'solution'}
                        className="text-xs text-brand-400 hover:text-brand-300 flex items-center gap-1 font-semibold"
                      >
                        {uploadingTarget === 'solution' ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin text-brand-400" />
                        ) : (
                          <ImageIcon className="w-3.5 h-3.5" />
                        )}
                        <span>{solutionImageUrl ? 'Change Solution Image' : 'Attach Solution Image'}</span>
                      </button>
                    </div>
                  </div>

                  <textarea
                    rows={3}
                    value={solutionText}
                    onChange={(e) => setSolutionText(e.target.value)}
                    placeholder="Detailed derivation or reasoning shown after student submits... (supports $...$ and $$...$$ math)"
                    className="w-full bg-slate-950 border border-slate-800 rounded-xl p-3 text-xs text-slate-100 focus:outline-none focus:border-brand-500 leading-relaxed font-sans"
                  />

                  {solutionImageUrl && (
                    <div className="mt-2 p-2 bg-slate-950 border border-slate-800 rounded-xl flex items-center justify-between gap-3">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <img
                          src={solutionImageUrl}
                          alt="Solution Illustration"
                          className="w-14 h-14 rounded-lg object-contain bg-slate-900 border border-slate-700/60 p-0.5"
                        />
                        <div className="text-xs min-w-0">
                          <p className="text-slate-200 font-medium truncate max-w-xs">{solutionImageUrl.split('/').pop()}</p>
                          <p className="text-emerald-400 text-[11px]">Solution diagram attached</p>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setSolutionImageUrl('');
                          setSolutionImageAsset(null);
                        }}
                        className="text-slate-400 hover:text-rose-400 p-1 text-xs"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  )}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1">
                    Video Solution URL (Optional YouTube or video link)
                  </label>
                  <input
                    type="text"
                    value={solutionVideoUrl}
                    onChange={(e) => setSolutionVideoUrl(e.target.value)}
                    placeholder="https://www.youtube.com/watch?v=..."
                    className="w-full bg-slate-950 border border-slate-800 rounded-xl p-2.5 text-xs text-slate-100 focus:outline-none focus:border-brand-500 font-mono"
                  />
                </div>
              </div>
            </>
          )}

          {/* PYQ Tag Toggle */}
          <div className="pt-2 border-t border-slate-800">
            <div className="flex items-center gap-2 mb-2">
              <input
                type="checkbox"
                id="is_pyq"
                checked={isPyq}
                onChange={(e) => setIsPyq(e.target.checked)}
                className="w-4 h-4 rounded border-slate-800 bg-slate-950 text-amber-500"
              />
              <label htmlFor="is_pyq" className="text-xs font-bold text-slate-200 cursor-pointer flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-amber-400" />
                Tag as Previous Year Question (PYQ)
              </label>
            </div>

            {isPyq && (
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 p-3 bg-slate-950/60 rounded-xl border border-amber-500/20">
                <div>
                  <label className="block text-[10px] font-semibold text-slate-400 mb-1">Exam *</label>
                  <select
                    value={pyqExam}
                    onChange={(e) => setPyqExam(e.target.value)}
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2 text-xs text-slate-100 focus:outline-none focus:border-brand-500"
                  >
                    {exams.map((ex) => (
                      <option key={ex.id} value={ex.id}>{ex.name}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[10px] font-semibold text-slate-400 mb-1">Year *</label>
                  <input
                    type="number"
                    min={1990}
                    max={2030}
                    value={pyqYear}
                    onChange={(e) => setPyqYear(parseInt(e.target.value) || 2024)}
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2 text-xs font-mono text-slate-100 focus:outline-none focus:border-brand-500"
                  />
                </div>
                <div>
                  <label className="block text-[10px] font-semibold text-slate-400 mb-1">Shift / Paper</label>
                  <input
                    type="text"
                    value={pyqShift}
                    onChange={(e) => setPyqShift(e.target.value)}
                    placeholder="e.g. Jan 27 Shift 1"
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2 text-xs text-slate-100 focus:outline-none focus:border-brand-500"
                  />
                </div>
              </div>
            )}
          </div>

          {/* Modal Footer */}
          <div className="pt-4 border-t border-slate-800 flex justify-end gap-3">
            <Button type="button" variant="outline" onClick={onClose} className="border-slate-800 text-slate-300">
              Cancel
            </Button>
            <Button type="submit" disabled={isSaving} className="bg-brand-500 hover:bg-brand-600 text-white font-semibold">
              {isSaving && <Loader2 className="w-4 h-4 mr-2 animate-spin" />}
              {editingQuestion ? 'Update Question' : 'Save Question'}
            </Button>
          </div>
        </form>
      </div>
      <LocationPickerModal
        isOpen={isLocationModalOpen}
        onClose={() => setIsLocationModalOpen(false)}
        title="Pick Syllabus Location (Course > Class > Subject > Chapter)"
        onSelect={(loc) => {
          setSubjectId(String(loc.subjectId));
          setChapterId(loc.chapterId);
          setPickedLabel(
            `${loc.courseTitle ? `${loc.courseTitle} > ` : ''}${loc.className} > ${loc.subjectName} > ${loc.chapterName}`
          );
          setIsLocationModalOpen(false);
        }}
      />
    </div>
  );
};
