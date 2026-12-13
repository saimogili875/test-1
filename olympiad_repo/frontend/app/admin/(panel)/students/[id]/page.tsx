'use client';

import React, { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import {
  ArrowLeft,
  Ban,
  CheckCircle2,
  Loader2,
  LogOut,
  ShieldCheck,
} from 'lucide-react';
import { apiClient, ApiError } from '@/lib/api-client';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { StudentOverviewPayload, StudentTabs } from '@/components/admin/StudentTabs';

export default function AdminStudentDetailPage() {
  const params = useParams<{ id: string }>();
  const studentId = params?.id || '';

  const [overview, setOverview] = useState<StudentOverviewPayload | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isActing, setIsActing] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  const showFeedback = useCallback((type: 'success' | 'error', message: string) => {
    setFeedback({ type, message });
    setTimeout(() => setFeedback(null), 5000);
  }, []);

  const loadOverview = useCallback(async () => {
    if (!studentId) return;
    try {
      const res = await apiClient.get<StudentOverviewPayload>(`/admin/students/${studentId}/`);
      setOverview(res);
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to load student.');
    } finally {
      setIsLoading(false);
    }
  }, [studentId, showFeedback]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const handleToggleBlock = async () => {
    if (!overview) return;
    setIsActing(true);
    try {
      const res = await apiClient.post<{ message: string }>(`/admin/students/${overview.id}/toggle-block/`, {});
      showFeedback('success', res.message || 'Status updated.');
      await loadOverview();
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to update status.');
    } finally {
      setIsActing(false);
    }
  };

  const handleForceLogout = async () => {
    if (!overview) return;
    setIsActing(true);
    try {
      const res = await apiClient.post<{ message: string }>(`/admin/students/${overview.id}/force-logout/`, {});
      showFeedback('success', res.message || 'Student logged out.');
      await loadOverview();
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to force logout.');
    } finally {
      setIsActing(false);
    }
  };

  if (isLoading) {
    return (
      <div className="py-20 flex justify-center text-slate-400">
        <Loader2 className="w-6 h-6 animate-spin text-brand-400" />
      </div>
    );
  }

  if (!overview) {
    return (
      <div className="max-w-3xl mx-auto py-16 text-center space-y-4">
        <p className="text-sm text-rose-400">Student record not found.</p>
        <Link href="/admin/students" className="text-xs text-brand-400 underline">
          Back to Students
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-6xl mx-auto pb-16">
      <div>
        <Link
          href="/admin/students"
          className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-white mb-3"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Back to Students
        </Link>

        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-bold text-white">{overview.full_name}</h1>
              {overview.student_code && (
                <span className="text-xs font-mono px-2.5 py-0.5 rounded-md bg-brand-500/15 border border-brand-500/30 text-brand-300">
                  {overview.student_code}
                </span>
              )}
              <Badge variant={overview.is_active ? 'emerald' : 'rose'}>
                {overview.is_active ? (
                  <span className="flex items-center gap-1">
                    <CheckCircle2 className="w-3 h-3" /> Active
                  </span>
                ) : (
                  'Blocked'
                )}
              </Badge>
            </div>
            <p className="text-xs text-slate-400">
              {overview.email || overview.email_masked}{' '}
              {(overview.phone_number || overview.phone_masked)
                ? `· ${overview.phone_number || overview.phone_masked}`
                : ''}{' '}
              · Joined {new Date(overview.date_joined).toLocaleDateString()} · Last login:{' '}
              {overview.last_login ? new Date(overview.last_login).toLocaleString() : 'Never'}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={isActing}
              onClick={handleForceLogout}
              className="border-amber-500/30 text-amber-300 hover:bg-amber-500/10 gap-1.5 text-xs"
            >
              <LogOut className="w-3.5 h-3.5" /> Force Logout
            </Button>
            <Button
              size="sm"
              disabled={isActing}
              onClick={handleToggleBlock}
              className={`gap-1.5 text-xs ${
                overview.is_active
                  ? 'bg-rose-600 hover:bg-rose-500 text-white'
                  : 'bg-emerald-600 hover:bg-emerald-500 text-white'
              }`}
            >
              {overview.is_active ? (
                <>
                  <Ban className="w-3.5 h-3.5" /> Block Student
                </>
              ) : (
                <>
                  <ShieldCheck className="w-3.5 h-3.5" /> Unblock Student
                </>
              )}
            </Button>
          </div>
        </div>
      </div>

      {feedback && (
        <div
          className={`p-3 rounded-xl border text-xs ${
            feedback.type === 'success'
              ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
              : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
          }`}
        >
          {feedback.message}
        </div>
      )}

      <StudentTabs
        studentId={overview.id}
        overview={overview}
        onRefreshOverview={loadOverview}
        onFeedback={showFeedback}
      />
    </div>
  );
}
