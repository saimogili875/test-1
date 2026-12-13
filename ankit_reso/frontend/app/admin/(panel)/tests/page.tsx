'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { apiClient, ApiError } from '@/lib/api-client';
import { asList } from '@/lib/api-utils';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import {
  Clock,
  Plus,
  Edit2,
  Trash2,
  CheckCircle,
  AlertCircle,
  Loader2,
  CheckSquare,
  Square,
  BarChart2,
  Award,
  Users,
  Calendar,
  Search,
} from 'lucide-react';
import { QuestionFormModal, QuestionItem as ModalQuestionItem } from '@/components/admin/questions';

interface QuestionItem {
  id: string;
  question_text: string;
  question_type: string;
  difficulty: string;
  subject_name?: string;
  subject_label?: string;
  chapter_name?: string;
}

interface CourseOption {
  id: string;
  title: string;
}

interface StudentOption {
  id: string;
  email: string;
  username: string;
  first_name?: string;
  last_name?: string;
}

const TEST_TYPE_LABELS: Record<string, string> = {
  MOCK: 'Full Length Mock',
  PYQ: 'Previous Year Paper',
  CHAPTER: 'Chapter Wise',
  SECTIONAL: 'Sectional',
  FULL: 'Full Length Mock',
  SUBJECT: 'Sectional',
};

const AUDIENCE_LABELS: Record<string, string> = {
  ALL_LOGGED_IN: 'All Logged-in Students',
  SELECTED_COURSES: 'Selected Courses',
  SELECTED_STUDENTS: 'Selected Students',
};

interface TestItem {
  id: string;
  title: string;
  description: string;
  test_type: 'MOCK' | 'PYQ' | 'CHAPTER' | 'SECTIONAL' | string;
  duration_minutes: number;
  total_marks: number;
  positive_marks?: number;
  negative_marks?: number;
  is_published: boolean;
  rank_board_enabled?: boolean;
  audience?: 'ALL_LOGGED_IN' | 'SELECTED_COURSES' | 'SELECTED_STUDENTS';
  audience_courses?: string[];
  audience_students?: string[];
  start_time?: string | null;
  end_time?: string | null;
  exam?: string;
  exam_name?: string;
  questions_count: number;
  attempts_count: number;
  used_in?: Array<{ course_id: string; course_title: string; section_title: string; item_title: string }>;
  test_questions?: Array<{ question: string }>;
}

function toLocalDateTimeInput(iso?: string | null): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '';
  const offset = dt.getTimezoneOffset() * 60000;
  return new Date(dt.getTime() - offset).toISOString().slice(0, 16);
}

export default function AdminTestsPage() {
  const [tests, setTests] = useState<TestItem[]>([]);
  const [allQuestions, setAllQuestions] = useState<QuestionItem[]>([]);
  const [courses, setCourses] = useState<CourseOption[]>([]);
  const [students, setStudents] = useState<StudentOption[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  // Form Modal State
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [editingTest, setEditingTest] = useState<Partial<TestItem> | null>(null);
  const [selectedQuestionIds, setSelectedQuestionIds] = useState<string[]>([]);
  const [qSearch, setQSearch] = useState('');
  const [qTypeFilter, setQTypeFilter] = useState<'ALL' | 'SINGLE' | 'MULTIPLE' | 'NUMERICAL'>('ALL');
  const [isQuickQModalOpen, setIsQuickQModalOpen] = useState(false);
  const [isSavingQuickQ, setIsSavingQuickQ] = useState(false);
  const [examsList, setExamsList] = useState<Array<{ id: string; name: string }>>([]);
  const [studentSearch, setStudentSearch] = useState('');

  const fetchTests = async () => {
    setIsLoading(true);
    try {
      const [tRes, qRes, cRes, sRes, eRes] = await Promise.all([
        apiClient.get<TestItem[]>('/admin-panel/tests/?page_size=100'),
        apiClient.get<{ results?: QuestionItem[] } | QuestionItem[]>('/admin-panel/questions/?page_size=100'),
        apiClient.get<CourseOption[]>('/admin-panel/courses/?page_size=100').catch(() => []),
        apiClient.get<StudentOption[]>('/admin-panel/students/?page_size=100').catch(() => []),
        apiClient.get<Array<{ id: string; name: string }>>('/admin-panel/exams/').catch(() => []),
      ]);
      setTests(asList<TestItem>(tRes));
      setAllQuestions(asList<QuestionItem>(qRes));
      setCourses(asList<CourseOption>(cRes));
      setStudents(asList<StudentOption>(sRes));
      setExamsList(asList<{ id: string; name: string }>(eRes));
    } catch (err: unknown) {
      const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Failed to fetch exams';
      setFeedback({ type: 'error', message: msg });
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchTests();
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search);
      if (params.get('create') === 'true' || params.get('action') === 'create') {
        handleOpenCreate();
      }
    }
  }, []);

  const handleOpenCreate = () => {
    setEditingTest({
      title: '',
      description: '',
      test_type: 'MOCK',
      duration_minutes: 180,
      total_marks: 300,
      positive_marks: 4,
      negative_marks: 1,
      is_published: false,
      rank_board_enabled: true,
      audience: 'ALL_LOGGED_IN',
      audience_courses: [],
      audience_students: [],
      start_time: '',
      end_time: '',
    });
    setSelectedQuestionIds([]);
    setQSearch('');
    setStudentSearch('');
    setIsModalOpen(true);
  };

  const handleOpenEdit = async (test: TestItem) => {
    setQSearch('');
    setStudentSearch('');
    try {
      const detail = await apiClient.get<TestItem>(`/admin-panel/tests/${test.id}/`);
      setEditingTest({
        ...detail,
        audience: detail.audience || 'ALL_LOGGED_IN',
        audience_courses: detail.audience_courses || [],
        audience_students: detail.audience_students || [],
        start_time: toLocalDateTimeInput(detail.start_time),
        end_time: toLocalDateTimeInput(detail.end_time),
      });
      const qIds = (detail.test_questions || []).map((tq) => String(tq.question));
      setSelectedQuestionIds(qIds);
      setIsModalOpen(true);
    } catch {
      setEditingTest({
        ...test,
        audience: test.audience || 'ALL_LOGGED_IN',
        audience_courses: test.audience_courses || [],
        audience_students: test.audience_students || [],
        start_time: toLocalDateTimeInput(test.start_time),
        end_time: toLocalDateTimeInput(test.end_time),
      });
      setSelectedQuestionIds([]);
      setIsModalOpen(true);
    }
  };

  const toggleQuestionSelect = (qId: string) => {
    setSelectedQuestionIds((prev) =>
      prev.includes(qId) ? prev.filter((id) => id !== qId) : [...prev, qId]
    );
  };

  const handleTogglePublish = async (test: TestItem) => {
    try {
      await apiClient.patch(`/admin-panel/tests/${test.id}/`, {
        is_published: !test.is_published,
      });
      setTests((prev) =>
        prev.map((t) => (t.id === test.id ? { ...t, is_published: !test.is_published } : t))
      );
      setFeedback({
        type: 'success',
        message: `Exam "${test.title}" ${!test.is_published ? 'published' : 'moved to draft'}.`,
      });
    } catch (err) {
      setFeedback({
        type: 'error',
        message: err instanceof ApiError ? err.message : 'Failed to toggle publish state.',
      });
    }
  };

  const handleSaveTest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingTest) return;
    setIsSaving(true);
    setFeedback(null);

    try {
      const payload = {
        ...editingTest,
        duration_minutes: Number(editingTest.duration_minutes) || 180,
        total_marks: editingTest.total_marks !== undefined && editingTest.total_marks !== null ? Number(editingTest.total_marks) : 300,
        positive_marks: editingTest.positive_marks !== undefined && editingTest.positive_marks !== null ? Number(editingTest.positive_marks) : 4,
        negative_marks: editingTest.negative_marks !== undefined && editingTest.negative_marks !== null ? Number(editingTest.negative_marks) : 1,
        audience: editingTest.audience || 'ALL_LOGGED_IN',
        audience_courses: editingTest.audience === 'SELECTED_COURSES' ? editingTest.audience_courses || [] : [],
        audience_students: editingTest.audience === 'SELECTED_STUDENTS' ? editingTest.audience_students || [] : [],
        start_time: editingTest.start_time && !Number.isNaN(Date.parse(editingTest.start_time))
          ? new Date(editingTest.start_time).toISOString()
          : null,
        end_time: editingTest.end_time && !Number.isNaN(Date.parse(editingTest.end_time))
          ? new Date(editingTest.end_time).toISOString()
          : null,
        question_ids: selectedQuestionIds,
      };

      if (editingTest.id) {
        await apiClient.put(`/admin-panel/tests/${editingTest.id}/`, payload);
        setFeedback({ type: 'success', message: 'Exam updated successfully!' });
      } else {
        await apiClient.post('/admin-panel/tests/', payload);
        setFeedback({ type: 'success', message: 'New Exam created successfully!' });
      }
      setIsModalOpen(false);
      setEditingTest(null);
      fetchTests();
    } catch (err: unknown) {
      let message = 'Save failed';
      if (err && typeof err === 'object' && 'data' in err && (err as { data: unknown }).data) {
        const data = (err as { data: unknown }).data;
        if (typeof data === 'string') {
          message = data;
        } else if (typeof data === 'object' && data !== null) {
          const lines = Object.entries(data as Record<string, unknown>).map(([field, val]) => {
            const prefix = field === 'detail' || field === 'error' || field === 'non_field_errors' ? '' : `${field}: `;
            const valStr = Array.isArray(val) ? val.join(', ') : String(val);
            return `${prefix}${valStr}`;
          });
          message = lines.join(' | ') || (err instanceof Error ? err.message : 'Save failed');
        }
      } else if (err instanceof Error) {
        message = err.message;
      }
      setFeedback({ type: 'error', message });
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteTest = async (id: string) => {
    if (!confirm('Are you sure you want to delete this exam? Student attempts on it may be deleted.')) return;
    try {
      await apiClient.delete(`/admin-panel/tests/${id}/`);
      setFeedback({ type: 'success', message: 'Exam deleted successfully.' });
      fetchTests();
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 409) {
        const usedIn = (err.data as { used_in?: Array<{ course_title: string; section_title: string }> })?.used_in || [];
        const courseNames = Array.from(new Set(usedIn.map((u) => u.course_title))).join(', ');
        setFeedback({
          type: 'error',
          message: `Cannot delete exam: it is currently used in courses (${courseNames || 'active courses'}). Remove it from those courses first.`,
        });
      } else {
        setFeedback({ type: 'error', message: err instanceof Error ? err.message : 'Delete failed' });
      }
    }
  };

  const handleSaveQuickQuestion = async (payload: Partial<ModalQuestionItem>) => {
    setIsSavingQuickQ(true);
    try {
      const created = await apiClient.post<QuestionItem>('/admin-panel/questions/', payload);
      setAllQuestions((prev) => [created, ...prev]);
      setSelectedQuestionIds((prev) => (prev.includes(created.id) ? prev : [...prev, created.id]));
      setIsQuickQModalOpen(false);
    } finally {
      setIsSavingQuickQ(false);
    }
  };

  const filteredQuestions = allQuestions.filter((q) => {
    if (qTypeFilter !== 'ALL' && q.question_type !== qTypeFilter) return false;
    return `${q.question_text} ${q.subject_label || ''} ${q.chapter_name || ''}`
      .toLowerCase()
      .includes(qSearch.trim().toLowerCase());
  });

  const filteredStudents = students.filter((s) =>
    `${s.first_name || ''} ${s.last_name || ''} ${s.email} ${s.username}`
      .toLowerCase()
      .includes(studentSearch.trim().toLowerCase())
  );

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-16">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-black tracking-tight text-white flex items-center gap-2">
            <Clock className="w-6 h-6 text-indigo-400" />
            <span>Exams</span>
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Create exams from Question Bank, configure audience &amp; time window, publish, and view rank boards &amp; results.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link href="/admin/test-analytics">
            <Button variant="outline" size="sm" className="gap-1.5 text-xs border-slate-700 text-slate-200">
              <BarChart2 className="w-3.5 h-3.5 text-brand-400" /> Rank Board &amp; Analytics
            </Button>
          </Link>
          <Link href="/admin/results">
            <Button variant="outline" size="sm" className="gap-1.5 text-xs border-slate-700 text-slate-200">
              <Award className="w-3.5 h-3.5 text-amber-400" /> Results
            </Button>
          </Link>
          <Button
            variant="primary"
            size="sm"
            onClick={handleOpenCreate}
            className="gap-2 text-xs font-bold bg-indigo-600 hover:bg-indigo-500 shadow-md shadow-indigo-600/20"
          >
            <Plus className="w-4 h-4" />
            <span>Create Exam</span>
          </Button>
        </div>
      </div>

      {/* Feedback Banner */}
      {feedback && (
        <div
          className={`p-4 rounded-xl text-xs flex items-center justify-between border ${
            feedback.type === 'success'
              ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
              : 'bg-rose-500/10 border-rose-500/30 text-rose-400'
          }`}
        >
          <div className="flex items-center gap-2">
            {feedback.type === 'success' ? <CheckCircle className="w-4 h-4" /> : <AlertCircle className="w-4 h-4" />}
            <span>{feedback.message}</span>
          </div>
          <button type="button" onClick={() => setFeedback(null)} className="hover:opacity-75">
            ✕
          </button>
        </div>
      )}

      {/* Exam List */}
      {isLoading ? (
        <div className="flex items-center justify-center min-h-[300px]">
          <Loader2 className="w-8 h-8 text-indigo-500 animate-spin" />
        </div>
      ) : tests.length === 0 ? (
        <Card className="p-12 text-center space-y-3 bg-slate-900 border-slate-800">
          <Clock className="w-12 h-12 text-slate-500 mx-auto" />
          <h3 className="text-base font-bold text-slate-200">No Exams Created Yet</h3>
          <p className="text-xs text-slate-400 max-w-sm mx-auto">
            Click &quot;Create Exam&quot; above to build timed exams and set who can write them.
          </p>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {tests.map((test) => (
            <Card key={test.id} className="p-5 bg-slate-900 border-slate-800 space-y-4 hover:border-slate-700">
              <div className="flex items-start justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => handleTogglePublish(test)}
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${
                      test.is_published
                        ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                        : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                    }`}
                  >
                    {test.is_published ? 'Published' : 'Draft'}
                  </button>
                  <Badge variant="outline" className="border-indigo-500/30 text-indigo-300 bg-indigo-950/30 text-[10px] gap-1">
                    <Users className="w-2.5 h-2.5" />
                    {AUDIENCE_LABELS[test.audience || 'ALL_LOGGED_IN'] || 'All Students'}
                  </Badge>
                </div>
                <div className="flex items-center gap-1.5">
                  <Link href={`/admin/test-analytics?test=${test.id}`}>
                    <Button variant="outline" size="sm" className="h-7 px-2 text-[11px] border-slate-700 text-slate-300 gap-1">
                      <BarChart2 className="w-3 h-3" /> Rank Board
                    </Button>
                  </Link>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleOpenEdit(test)}
                    className="p-1.5 h-auto border-slate-700"
                  >
                    <Edit2 className="w-3.5 h-3.5 text-slate-300" />
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleDeleteTest(test.id)}
                    className="p-1.5 h-auto border-rose-950 text-rose-400 hover:bg-rose-950/30"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </Button>
                </div>
              </div>

              <div>
                <span className="text-[10px] font-bold font-mono text-indigo-400 bg-indigo-950/60 px-2 py-0.5 rounded border border-indigo-900">
                  {TEST_TYPE_LABELS[test.test_type] || test.test_type} • {test.duration_minutes} Mins
                </span>
                <h3 className="font-extrabold text-base text-white mt-1.5">{test.title}</h3>
                <p className="text-xs text-slate-400 mt-0.5 line-clamp-2">{test.description || 'Timed CBT examination'}</p>
                {(test.start_time || test.end_time) && (
                  <p className="text-[11px] text-slate-400 mt-1.5 flex items-center gap-1 font-mono">
                    <Calendar className="w-3 h-3 text-brand-400" />
                    {test.start_time ? new Date(test.start_time).toLocaleString('en-IN', { dateStyle: 'short', timeStyle: 'short' }) : 'Anytime'}
                    {' → '}
                    {test.end_time ? new Date(test.end_time).toLocaleString('en-IN', { dateStyle: 'short', timeStyle: 'short' }) : 'No end'}
                  </p>
                )}
              </div>

              <div className="grid grid-cols-3 gap-2 p-2.5 rounded-xl bg-slate-950 border border-slate-800 text-center text-xs">
                <div>
                  <div className="text-[10px] text-slate-500">Marks</div>
                  <div className="font-bold text-white">{test.total_marks}</div>
                </div>
                <div>
                  <div className="text-[10px] text-slate-500">Questions</div>
                  <div className="font-bold text-indigo-400">{test.questions_count}</div>
                </div>
                <div>
                  <div className="text-[10px] text-slate-500">Attempts</div>
                  <div className="font-bold text-emerald-400">{test.attempts_count}</div>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* CREATE / EDIT EXAM MODAL */}
      {isModalOpen && editingTest && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm animate-in fade-in">
          <Card className="w-full max-w-3xl max-h-[92vh] overflow-y-auto p-6 bg-slate-900 border-slate-800 space-y-5">
            <h3 className="text-lg font-bold text-white">
              {editingTest.id ? 'Edit Exam' : 'Create Exam'}
            </h3>

            <form onSubmit={handleSaveTest} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-slate-400">Exam Title *</label>
                <input
                  type="text"
                  required
                  value={editingTest.title || ''}
                  onChange={(e) => setEditingTest({ ...editingTest, title: e.target.value })}
                  placeholder="e.g. All-India JEE Mock Test #01"
                  className="w-full mt-1 p-2.5 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                />
              </div>

              <div>
                <label className="text-xs font-semibold text-slate-400">Description</label>
                <textarea
                  rows={2}
                  value={editingTest.description || ''}
                  onChange={(e) => setEditingTest({ ...editingTest, description: e.target.value })}
                  className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-semibold text-slate-400">Pattern Type</label>
                  <select
                    value={editingTest.test_type || 'MOCK'}
                    onChange={(e) => setEditingTest({ ...editingTest, test_type: e.target.value as TestItem['test_type'] })}
                    className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                  >
                    <option value="MOCK">Full Length Mock</option>
                    <option value="PYQ">Previous Year Paper</option>
                    <option value="CHAPTER">Chapter Wise</option>
                    <option value="SECTIONAL">Sectional</option>
                  </select>
                </div>

                <div>
                  <label className="text-xs font-semibold text-slate-400">Duration (Minutes)</label>
                  <input
                    type="number"
                    min={1}
                    value={editingTest.duration_minutes ?? ''}
                    onChange={(e) => {
                      const val = e.target.value;
                      setEditingTest({
                        ...editingTest,
                        duration_minutes: val === '' ? (undefined as unknown as number) : parseInt(val, 10),
                      });
                    }}
                    className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                  />
                </div>

                <div>
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-slate-400">Total Marks</label>
                    <button
                      type="button"
                      onClick={() => {
                        const pos = Number(editingTest.positive_marks ?? 4);
                        setEditingTest({ ...editingTest, total_marks: selectedQuestionIds.length * pos });
                      }}
                      className="text-[10px] text-indigo-400 hover:underline font-semibold"
                    >
                      Auto ({selectedQuestionIds.length}×{editingTest.positive_marks ?? 4})
                    </button>
                  </div>
                  <input
                    type="number"
                    min={0}
                    value={editingTest.total_marks ?? ''}
                    onChange={(e) => {
                      const val = e.target.value;
                      setEditingTest({
                        ...editingTest,
                        total_marks: val === '' ? (undefined as unknown as number) : parseInt(val, 10),
                      });
                    }}
                    className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-slate-400">Positive Marks / Question (+)</label>
                  <input
                    type="number"
                    min={0}
                    step="0.5"
                    value={editingTest.positive_marks ?? 4}
                    onChange={(e) =>
                      setEditingTest({ ...editingTest, positive_marks: parseFloat(e.target.value) || 0 })
                    }
                    className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-slate-400">Negative Marks / Wrong (-)</label>
                  <input
                    type="number"
                    min={0}
                    step="0.25"
                    value={editingTest.negative_marks ?? 1}
                    onChange={(e) =>
                      setEditingTest({ ...editingTest, negative_marks: parseFloat(e.target.value) || 0 })
                    }
                    className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                  />
                </div>
              </div>

              {/* TIME WINDOW */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-3.5 rounded-xl bg-slate-950 border border-slate-800">
                <div>
                  <label className="text-xs font-semibold text-slate-300">Start Time (optional)</label>
                  <input
                    type="datetime-local"
                    value={editingTest.start_time || ''}
                    onChange={(e) => setEditingTest({ ...editingTest, start_time: e.target.value })}
                    className="w-full mt-1 p-2 bg-slate-900 border border-slate-800 rounded-lg text-xs text-white"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-slate-300">End Time (optional)</label>
                  <input
                    type="datetime-local"
                    value={editingTest.end_time || ''}
                    onChange={(e) => setEditingTest({ ...editingTest, end_time: e.target.value })}
                    className="w-full mt-1 p-2 bg-slate-900 border border-slate-800 rounded-lg text-xs text-white"
                  />
                </div>
              </div>

              {/* AUDIENCE PICKER */}
              <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
                <label className="block text-xs font-bold uppercase tracking-wider text-slate-300">
                  Who Can See &amp; Write This Exam (Audience)
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  {(
                    [
                      { id: 'ALL_LOGGED_IN', label: 'All Logged-in Students' },
                      { id: 'SELECTED_COURSES', label: 'Selected Courses' },
                      { id: 'SELECTED_STUDENTS', label: 'Selected Students' },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setEditingTest({ ...editingTest, audience: opt.id })}
                      className={`px-3 py-2 rounded-lg text-xs font-semibold border transition-all ${
                        (editingTest.audience || 'ALL_LOGGED_IN') === opt.id
                          ? 'bg-indigo-600 text-white border-indigo-500'
                          : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>

                {editingTest.audience === 'SELECTED_COURSES' && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 max-h-40 overflow-y-auto pt-1">
                    {courses.map((c) => {
                      const list = editingTest.audience_courses || [];
                      const checked = list.includes(c.id);
                      return (
                        <label
                          key={c.id}
                          className="flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200 cursor-pointer"
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(e) =>
                              setEditingTest({
                                ...editingTest,
                                audience_courses: e.target.checked
                                  ? [...list, c.id]
                                  : list.filter((id) => id !== c.id),
                              })
                            }
                          />
                          <span className="truncate">{c.title}</span>
                        </label>
                      );
                    })}
                  </div>
                )}

                {editingTest.audience === 'SELECTED_STUDENTS' && (
                  <div className="space-y-2 pt-1">
                    <input
                      type="text"
                      value={studentSearch}
                      onChange={(e) => setStudentSearch(e.target.value)}
                      placeholder="Filter students by name or email..."
                      className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                    />
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 max-h-40 overflow-y-auto">
                      {filteredStudents.map((s) => {
                        const list = editingTest.audience_students || [];
                        const checked = list.includes(s.id);
                        return (
                          <label
                            key={s.id}
                            className="flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-200 cursor-pointer"
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) =>
                                setEditingTest({
                                  ...editingTest,
                                  audience_students: e.target.checked
                                    ? [...list, s.id]
                                    : list.filter((id) => id !== s.id),
                                })
                              }
                            />
                            <span className="truncate">
                              {s.first_name || s.username} ({s.email})
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>

              {/* Question Picker from Question Bank */}
              <div className="space-y-2 pt-2 border-t border-slate-800">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="text-xs font-semibold text-slate-300">
                    Questions from Question Bank ({selectedQuestionIds.length} Selected)
                  </label>
                  <div className="flex items-center gap-2">
                    <div className="relative w-48">
                      <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-2" />
                      <input
                        type="text"
                        value={qSearch}
                        onChange={(e) => setQSearch(e.target.value)}
                        placeholder="Search questions..."
                        className="w-full pl-8 pr-2 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs text-white"
                      />
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => setIsQuickQModalOpen(true)}
                      className="h-7 px-2.5 text-[11px] border-indigo-500/40 text-indigo-300 hover:bg-indigo-500/10 gap-1"
                    >
                      <Plus className="w-3 h-3" />
                      <span>New Question</span>
                    </Button>
                  </div>
                </div>

                {/* Question Type Filter + Bulk Actions */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1.5">
                    {(
                      [
                        { id: 'ALL', label: 'All Types' },
                        { id: 'SINGLE', label: 'Single Choice' },
                        { id: 'MULTIPLE', label: 'Multiple Correct' },
                        { id: 'NUMERICAL', label: 'Integer / Numerical' },
                      ] as const
                    ).map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => setQTypeFilter(t.id)}
                        className={`px-2.5 py-1 rounded-lg text-[10px] font-bold border transition-colors ${
                          qTypeFilter === t.id
                            ? 'bg-indigo-600 text-white border-indigo-500'
                            : 'bg-slate-950 text-slate-400 border-slate-800 hover:text-white'
                        }`}
                      >
                        {t.label}
                      </button>
                    ))}
                  </div>
                  <div className="flex items-center gap-2 text-[10px]">
                    <button
                      type="button"
                      onClick={() => {
                        const filteredIds = filteredQuestions.map((q) => q.id);
                        setSelectedQuestionIds((prev) => Array.from(new Set([...prev, ...filteredIds])));
                      }}
                      className="text-indigo-400 hover:underline font-semibold"
                    >
                      Select Filtered ({filteredQuestions.length})
                    </button>
                    {selectedQuestionIds.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setSelectedQuestionIds([])}
                        className="text-rose-400 hover:underline font-semibold"
                      >
                        Clear All
                      </button>
                    )}
                  </div>
                </div>

                <div className="max-h-56 overflow-y-auto space-y-1.5 p-2 bg-slate-950 rounded-xl border border-slate-800">
                  {filteredQuestions.length === 0 ? (
                    <div className="p-4 text-center text-xs text-slate-500">
                      No matching questions found in Question Bank.
                    </div>
                  ) : (
                    filteredQuestions.map((q) => {
                      const orderIdx = selectedQuestionIds.indexOf(q.id);
                      const isChecked = orderIdx !== -1;
                      return (
                        <div
                          key={q.id}
                          onClick={() => toggleQuestionSelect(q.id)}
                          className={`p-2.5 rounded-lg border text-xs cursor-pointer flex items-start gap-2.5 transition-colors ${
                            isChecked
                              ? 'border-indigo-600 bg-indigo-950/30 text-white'
                              : 'border-slate-800/80 bg-slate-900/50 hover:bg-slate-900 text-slate-300'
                          }`}
                        >
                          <div className="pt-0.5 shrink-0 flex items-center gap-1.5">
                            {isChecked ? (
                              <CheckSquare className="w-4 h-4 text-indigo-400" />
                            ) : (
                              <Square className="w-4 h-4 text-slate-600" />
                            )}
                            {isChecked && (
                              <span className="text-[10px] font-bold px-1.5 py-0.2 rounded bg-indigo-500/20 text-indigo-300 font-mono">
                                #{orderIdx + 1}
                              </span>
                            )}
                          </div>
                          <div className="space-y-1">
                            <p className="line-clamp-2 leading-relaxed">{q.question_text}</p>
                            <div className="flex items-center gap-2 text-[10px] text-slate-500 font-mono">
                              <span>{q.question_type}</span>
                              <span>•</span>
                              <span>{q.difficulty}</span>
                              {(q.subject_label || q.subject_name) && (
                                <>
                                  <span>•</span>
                                  <span className="text-indigo-400 font-sans">{q.subject_label || q.subject_name}</span>
                                </>
                              )}
                            </div>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>

              <div className="flex flex-wrap gap-6 pt-2">
                <label className="flex items-center gap-2 cursor-pointer text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={Boolean(editingTest.is_published)}
                    onChange={(e) => setEditingTest({ ...editingTest, is_published: e.target.checked })}
                    className="w-4 h-4 rounded text-indigo-600"
                  />
                  <span>Publish Exam immediately</span>
                </label>

                <label className="flex items-center gap-2 cursor-pointer text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={editingTest.rank_board_enabled ?? true}
                    onChange={(e) => setEditingTest({ ...editingTest, rank_board_enabled: e.target.checked })}
                    className="w-4 h-4 rounded text-indigo-600"
                  />
                  <span>Enable Rank Board</span>
                </label>
              </div>

              {feedback && feedback.type === 'error' && (
                <div className="p-3 rounded-xl text-xs flex items-center justify-between border bg-rose-500/10 border-rose-500/30 text-rose-300">
                  <div className="flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
                    <span>{feedback.message}</span>
                  </div>
                  <button type="button" onClick={() => setFeedback(null)} className="hover:opacity-75">
                    ✕
                  </button>
                </div>
              )}

              <div className="flex justify-end gap-2 pt-4 border-t border-slate-800">
                <Button type="button" variant="outline" size="sm" onClick={() => setIsModalOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" size="sm" isLoading={isSaving} className="bg-indigo-600 font-bold">
                  Save Exam
                </Button>
              </div>
            </form>
          </Card>
        </div>
      )}

      {isQuickQModalOpen && (
        <QuestionFormModal
          isOpen={isQuickQModalOpen}
          onClose={() => setIsQuickQModalOpen(false)}
          onSave={handleSaveQuickQuestion}
          editingQuestion={null}
          treeSelection={{ level: 'ALL' }}
          defaultType={qTypeFilter === 'ALL' ? 'SINGLE' : qTypeFilter}
          exams={examsList}
          isSaving={isSavingQuickQ}
        />
      )}
    </div>
  );
}
