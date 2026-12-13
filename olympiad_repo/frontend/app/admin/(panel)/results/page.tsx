'use client';

import React, { useEffect, useState, useMemo } from 'react';
import { apiClient, ApiError } from '@/lib/api-client';
import { asList } from '@/lib/api-utils';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ImageUploader } from '@/components/admin/ImageUploader';
import {
  Award,
  Plus,
  Edit2,
  Trash2,
  CheckCircle,
  AlertCircle,
  Loader2,
  Search,
  UserCheck,
  ShieldAlert,
  Eye,
  EyeOff,
  Filter,
  Sparkles,
} from 'lucide-react';

interface StudentResult {
  id: string;
  name: string;
  exam: string;
  rank: string;
  year: number;
  photo?: string;
  consent_flag: boolean;
  is_published: boolean;
  display_order: number;
  notes?: string;
  created_at?: string;
  updated_at?: string;
}

export default function AdminResultsPage() {
  const [results, setResults] = useState<StudentResult[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  // Filters & Search
  const [searchQuery, setSearchQuery] = useState('');
  const [filterExam, setFilterExam] = useState<string>('all');
  const [filterStatus, setFilterStatus] = useState<'all' | 'published' | 'draft' | 'needs_consent'>('all');

  // Modal State
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingResult, setEditingResult] = useState<Partial<StudentResult> | null>(null);

  const fetchResults = async () => {
    setIsLoading(true);
    try {
      const data = await apiClient.get<StudentResult[]>('/admin-panel/results/');
      setResults(asList<StudentResult>(data));
    } catch (err: unknown) {
      console.error('[Admin Results fetch error]', err);
      const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Failed to load student results.';
      setFeedback({ type: 'error', message: msg });
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchResults();
  }, []);

  const openCreateModal = () => {
    const nextOrder = results.length > 0 ? Math.max(...results.map((r) => r.display_order || 0)) + 1 : 1;
    setEditingResult({
      name: '',
      exam: 'JEE Advanced',
      rank: '',
      year: new Date().getFullYear(),
      photo: '',
      consent_flag: true,
      is_published: true,
      display_order: nextOrder,
      notes: '',
    });
    setIsModalOpen(true);
  };

  const openEditModal = (item: StudentResult) => {
    setEditingResult({ ...item });
    setIsModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingResult) return;
    if (!editingResult.name?.trim()) {
      setFeedback({ type: 'error', message: 'Student name is required.' });
      return;
    }
    if (!editingResult.exam?.trim()) {
      setFeedback({ type: 'error', message: 'Exam name is required.' });
      return;
    }
    if (!editingResult.rank?.trim()) {
      setFeedback({ type: 'error', message: 'Rank or percentile is required.' });
      return;
    }

    setIsSaving(true);
    setFeedback(null);

    try {
      const payload = {
        ...editingResult,
        year: Number(editingResult.year) || new Date().getFullYear(),
        display_order: Number(editingResult.display_order) || 0,
      };

      if (editingResult.id) {
        await apiClient.put(`/admin-panel/results/${editingResult.id}/`, payload);
        setFeedback({ type: 'success', message: 'Student result updated successfully!' });
      } else {
        await apiClient.post('/admin-panel/results/', payload);
        setFeedback({ type: 'success', message: 'New student result created successfully!' });
      }

      setIsModalOpen(false);
      setEditingResult(null);
      fetchResults();
    } catch (err: unknown) {
      const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Failed to save result.';
      setFeedback({ type: 'error', message: msg });
    } finally {
      setIsSaving(false);
    }
  };

  const handleTogglePublished = async (item: StudentResult) => {
    try {
      const updated = !item.is_published;
      await apiClient.patch(`/admin-panel/results/${item.id}/`, { is_published: updated });
      setResults((prev) =>
        prev.map((r) => (r.id === item.id ? { ...r, is_published: updated } : r))
      );
      setFeedback({
        type: 'success',
        message: `"${item.name}" is now ${updated ? 'published' : 'hidden from public view'}.`,
      });
    } catch (err: unknown) {
      const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Failed to update status.';
      setFeedback({ type: 'error', message: msg });
    }
  };

  const handleDelete = async (item: StudentResult) => {
    if (!confirm(`Are you sure you want to delete the result for "${item.name}" (${item.rank})?`)) return;
    try {
      await apiClient.delete(`/admin-panel/results/${item.id}/`);
      setResults((prev) => prev.filter((r) => r.id !== item.id));
      setFeedback({ type: 'success', message: `Result for "${item.name}" deleted.` });
    } catch (err: unknown) {
      const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Delete failed.';
      setFeedback({ type: 'error', message: msg });
    }
  };

  // Distinct exams for filter pills
  const availableExams = useMemo(() => {
    const set = new Set<string>();
    results.forEach((r) => {
      if (r.exam) set.add(r.exam);
    });
    return Array.from(set).sort();
  }, [results]);

  // Filtered Results
  const filteredResults = useMemo(() => {
    return results.filter((r) => {
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const match =
          r.name.toLowerCase().includes(q) ||
          r.exam.toLowerCase().includes(q) ||
          r.rank.toLowerCase().includes(q) ||
          (r.notes && r.notes.toLowerCase().includes(q));
        if (!match) return false;
      }
      if (filterExam !== 'all' && r.exam !== filterExam) return false;
      if (filterStatus === 'published' && !r.is_published) return false;
      if (filterStatus === 'draft' && r.is_published) return false;
      if (filterStatus === 'needs_consent' && r.consent_flag) return false;
      return true;
    });
  }, [results, searchQuery, filterExam, filterStatus]);

  const stats = useMemo(() => {
    const total = results.length;
    const published = results.filter((r) => r.is_published && r.consent_flag).length;
    const pendingConsent = results.filter((r) => !r.consent_flag).length;
    return { total, published, pendingConsent };
  }, [results]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-black tracking-tight text-white flex items-center gap-2">
            <Award className="w-6 h-6 text-amber-400" />
            <span>Student Results &amp; Toppers</span>
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Manage verified student achievements, parental consent verification, and public website showcase
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="primary"
            size="sm"
            onClick={openCreateModal}
            className="gap-2 text-xs font-bold bg-amber-600 hover:bg-amber-500 text-white shadow-md shadow-amber-600/20"
          >
            <Plus className="w-4 h-4" />
            <span>Add Result</span>
          </Button>
        </div>
      </div>

      {/* Metric Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Card className="p-4 bg-slate-900 border-slate-800">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Total Entries</span>
            <Sparkles className="w-4 h-4 text-slate-500" />
          </div>
          <p className="text-2xl font-black text-white mt-2">{stats.total}</p>
        </Card>
        <Card className="p-4 bg-slate-900 border-slate-800">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Live on Website</span>
            <Eye className="w-4 h-4 text-emerald-400" />
          </div>
          <p className="text-2xl font-black text-emerald-400 mt-2">{stats.published}</p>
        </Card>
        <Card className="p-4 bg-slate-900 border-slate-800">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Needs Consent on File</span>
            <ShieldAlert className="w-4 h-4 text-amber-400" />
          </div>
          <p className="text-2xl font-black text-amber-400 mt-2">{stats.pendingConsent}</p>
        </Card>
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

      {/* Search & Filters Bar */}
      <div className="flex flex-col md:flex-row items-stretch md:items-center justify-between gap-3 p-4 bg-slate-900 border border-slate-800 rounded-xl">
        <div className="relative flex-1">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            placeholder="Search by student name, exam, rank, or notes..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-9 pr-3 py-1.5 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white placeholder-slate-500 focus:outline-none focus:border-amber-500"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 bg-slate-950 border border-slate-800 rounded-lg px-2 py-1">
            <Filter className="w-3.5 h-3.5 text-slate-500" />
            <select
              value={filterExam}
              onChange={(e) => setFilterExam(e.target.value)}
              className="bg-transparent text-xs text-slate-300 focus:outline-none cursor-pointer"
            >
              <option value="all">All Exams</option>
              {availableExams.map((exam) => (
                <option key={exam} value={exam}>
                  {exam}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-1 bg-slate-950 border border-slate-800 rounded-lg px-2 py-1">
            <select
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value as typeof filterStatus)}
              className="bg-transparent text-xs text-slate-300 focus:outline-none cursor-pointer"
            >
              <option value="all">All Statuses</option>
              <option value="published">Published</option>
              <option value="draft">Draft / Hidden</option>
              <option value="needs_consent">No Consent</option>
            </select>
          </div>
        </div>
      </div>

      {/* Results Grid / List */}
      {isLoading ? (
        <div className="flex items-center justify-center min-h-[300px]">
          <Loader2 className="w-8 h-8 text-amber-500 animate-spin" />
        </div>
      ) : filteredResults.length === 0 ? (
        <Card className="p-12 text-center bg-slate-900 border-slate-800">
          <Award className="w-12 h-12 text-slate-600 mx-auto mb-3" />
          <h3 className="text-base font-bold text-white">No Student Results Found</h3>
          <p className="text-xs text-slate-400 mt-1 max-w-sm mx-auto">
            {searchQuery || filterExam !== 'all' || filterStatus !== 'all'
              ? 'No student results match your search and filter criteria.'
              : 'Add your first verified topper or student rank achievement to showcase on the platform.'}
          </p>
          <Button
            variant="primary"
            size="sm"
            onClick={openCreateModal}
            className="mt-4 gap-2 text-xs font-bold bg-amber-600 hover:bg-amber-500 text-white"
          >
            <Plus className="w-4 h-4" />
            <span>Add Student Result</span>
          </Button>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filteredResults.map((item) => (
            <Card
              key={item.id}
              className="p-5 bg-slate-900 border-slate-800 space-y-4 hover:border-slate-700 transition-all flex flex-col justify-between"
            >
              <div className="space-y-3">
                {/* Header row: Status badges & actions */}
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <button
                      type="button"
                      onClick={() => handleTogglePublished(item)}
                      title="Click to toggle public visibility"
                      className="cursor-pointer transition-transform active:scale-95"
                    >
                      <Badge variant={item.is_published ? 'emerald' : 'slate'}>
                        {item.is_published ? (
                          <span className="flex items-center gap-1">
                            <Eye className="w-3 h-3 text-emerald-400" /> Published
                          </span>
                        ) : (
                          <span className="flex items-center gap-1">
                            <EyeOff className="w-3 h-3 text-slate-400" /> Hidden
                          </span>
                        )}
                      </Badge>
                    </button>

                    {item.consent_flag ? (
                      <Badge variant="blue">
                        <span className="flex items-center gap-1 text-[10px]">
                          <UserCheck className="w-3 h-3 text-blue-400" /> Consent OK
                        </span>
                      </Badge>
                    ) : (
                      <Badge variant="rose">
                        <span className="flex items-center gap-1 text-[10px]">
                          <ShieldAlert className="w-3 h-3 text-rose-400" /> No Consent
                        </span>
                      </Badge>
                    )}
                  </div>

                  <div className="flex items-center gap-1">
                    <span className="text-[10px] text-slate-500 font-mono">#{item.display_order}</span>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => openEditModal(item)}
                      className="p-1.5 h-auto ml-1 border-slate-700"
                    >
                      <Edit2 className="w-3.5 h-3.5 text-slate-300" />
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => handleDelete(item)}
                      className="p-1.5 h-auto border-rose-950 text-rose-400 hover:bg-rose-950/30"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                </div>

                {/* Profile Card & Info */}
                <div className="flex items-center gap-3">
                  <div className="relative w-14 h-14 rounded-full overflow-hidden bg-slate-950 border-2 border-slate-800 shrink-0 shadow-inner">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={item.photo || '/images/hero/slide-1.jpg'}
                      alt={item.name}
                      className="w-full h-full object-cover"
                      onError={(e) => {
                        (e.target as HTMLImageElement).src = '/images/hero/slide-1.jpg';
                      }}
                    />
                  </div>
                  <div className="min-w-0 flex-1">
                    <h3 className="font-extrabold text-base text-white truncate">{item.name}</h3>
                    <div className="flex items-center gap-1.5 mt-0.5 flex-wrap">
                      <span className="px-2 py-0.5 rounded bg-amber-500/10 border border-amber-500/20 text-amber-300 font-bold text-xs">
                        {item.rank}
                      </span>
                      <span className="text-xs text-slate-400 font-medium">{item.exam}</span>
                    </div>
                  </div>
                </div>

                {/* Year & Notes */}
                <div className="pt-2 border-t border-slate-800/80 text-xs text-slate-400 flex items-center justify-between">
                  <span>Batch Year: <strong className="text-slate-200">{item.year}</strong></span>
                  {item.notes && (
                    <span className="text-[11px] text-slate-500 truncate max-w-[150px]" title={item.notes}>
                      Note: {item.notes}
                    </span>
                  )}
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* CREATE / EDIT MODAL */}
      {isModalOpen && editingResult && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm animate-in fade-in">
          <Card className="w-full max-w-xl max-h-[90vh] overflow-y-auto p-6 bg-slate-900 border-slate-800 space-y-4">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-lg font-bold text-white flex items-center gap-2">
                <Award className="w-5 h-5 text-amber-400" />
                <span>{editingResult.id ? 'Edit Student Result' : 'Add New Student Result'}</span>
              </h3>
              <button
                type="button"
                onClick={() => setIsModalOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleSave} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-slate-300">
                    Student Full Name <span className="text-rose-400">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Rahul Sharma"
                    value={editingResult.name || ''}
                    onChange={(e) => setEditingResult({ ...editingResult, name: e.target.value })}
                    className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white focus:outline-none focus:border-amber-500"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-slate-300">
                    Target Exam <span className="text-rose-400">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. JEE Advanced, JEE Main, NEET"
                    value={editingResult.exam || ''}
                    onChange={(e) => setEditingResult({ ...editingResult, exam: e.target.value })}
                    className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white focus:outline-none focus:border-amber-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-semibold text-slate-300">
                    Rank / Percentile <span className="text-rose-400">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. AIR 42 or 99.8%ile"
                    value={editingResult.rank || ''}
                    onChange={(e) => setEditingResult({ ...editingResult, rank: e.target.value })}
                    className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white focus:outline-none focus:border-amber-500"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-slate-300">Exam Year</label>
                  <input
                    type="number"
                    value={editingResult.year ?? new Date().getFullYear()}
                    onChange={(e) =>
                      setEditingResult({
                        ...editingResult,
                        year: parseInt(e.target.value, 10) || new Date().getFullYear(),
                      })
                    }
                    className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white focus:outline-none focus:border-amber-500"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-slate-300">Display Order</label>
                  <input
                    type="number"
                    value={editingResult.display_order ?? 1}
                    onChange={(e) =>
                      setEditingResult({
                        ...editingResult,
                        display_order: parseInt(e.target.value, 10) || 0,
                      })
                    }
                    className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white focus:outline-none focus:border-amber-500"
                  />
                </div>
              </div>

              {/* Photo Upload via Shared ImageUploader */}
              <div className="pt-1">
                <ImageUploader
                  label="Student Photograph"
                  sublabel="Max 5MB (JPG, PNG, WebP)"
                  aspectRatioLabel="Auto-compressed to WebP (max 1200px width)"
                  uploadEndpoint={
                    editingResult.id
                      ? `/admin-panel/results/${editingResult.id}/upload-photo/`
                      : '/admin-panel/results/upload-photo/'
                  }
                  value={editingResult.photo || ''}
                  onChange={(url) => setEditingResult({ ...editingResult, photo: url })}
                  placeholder="https://... or /images/..."
                  previewAlt={editingResult.name || 'Topper photo'}
                  previewFallback="/images/hero/slide-1.jpg"
                />
              </div>

              {/* Consent and Publish toggles */}
              <div className="space-y-2 p-3 bg-slate-950 border border-slate-800 rounded-xl">
                <label className="flex items-start gap-2 cursor-pointer text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={Boolean(editingResult.consent_flag)}
                    onChange={(e) => setEditingResult({ ...editingResult, consent_flag: e.target.checked })}
                    className="w-4 h-4 mt-0.5 rounded text-amber-600 focus:ring-amber-500"
                  />
                  <div>
                    <span className="font-semibold text-white">Parental / Student Consent on File (Mandatory for Minors)</span>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      Confirm that explicit consent exists to publicly display this student&apos;s name, photo, and exam rank.
                    </p>
                  </div>
                </label>

                <label className="flex items-start gap-2 cursor-pointer text-xs text-slate-300 pt-2 border-t border-slate-900">
                  <input
                    type="checkbox"
                    checked={Boolean(editingResult.is_published)}
                    onChange={(e) => setEditingResult({ ...editingResult, is_published: e.target.checked })}
                    className="w-4 h-4 mt-0.5 rounded text-emerald-600 focus:ring-emerald-500"
                  />
                  <div>
                    <span className="font-semibold text-white">Publish on Website</span>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      Show in public toppers carousel and student results showcase.
                    </p>
                  </div>
                </label>
              </div>

              <div>
                <label className="text-xs font-semibold text-slate-300">
                  Internal Verification Notes / Consent Document ID
                </label>
                <textarea
                  rows={2}
                  placeholder="e.g. Consent form signed by parent on 2024-05-10, stored in folder #A-102"
                  value={editingResult.notes || ''}
                  onChange={(e) => setEditingResult({ ...editingResult, notes: e.target.value })}
                  className="w-full mt-1 p-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white focus:outline-none focus:border-amber-500"
                />
              </div>

              <div className="flex justify-end gap-2 pt-4 border-t border-slate-800">
                <Button type="button" variant="outline" size="sm" onClick={() => setIsModalOpen(false)}>
                  Cancel
                </Button>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  isLoading={isSaving}
                  className="bg-amber-600 hover:bg-amber-500 text-white"
                >
                  Save Result
                </Button>
              </div>
            </form>
          </Card>
        </div>
      )}
    </div>
  );
}
