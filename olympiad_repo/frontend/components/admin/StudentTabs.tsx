'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Award,
  BookOpen,
  CheckCircle,
  CreditCard,
  Loader2,
  Plus,
  Shield,
  TrendingUp,
  User as UserIcon,
  XCircle,
} from 'lucide-react';
import { apiClient, ApiError } from '@/lib/api-client';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';

export type StudentTabKey = 'overview' | 'courses' | 'progress' | 'exams' | 'payments' | 'activity';

interface TabConfigItem {
  key: StudentTabKey;
  label: string;
  endpointSuffix: string;
  icon: React.ComponentType<{ className?: string }>;
}

const STUDENT_TABS_CONFIG: TabConfigItem[] = [
  { key: 'overview', label: 'Overview', endpointSuffix: '', icon: UserIcon },
  { key: 'courses', label: 'Courses', endpointSuffix: '/courses/', icon: BookOpen },
  { key: 'progress', label: 'Progress', endpointSuffix: '/progress/', icon: TrendingUp },
  { key: 'exams', label: 'Exams', endpointSuffix: '/exams/', icon: Award },
  { key: 'payments', label: 'Payments', endpointSuffix: '/payments/', icon: CreditCard },
  { key: 'activity', label: 'Activity & Logins', endpointSuffix: '/activity/', icon: Activity },
];

export interface StudentOverviewPayload {
  id: string;
  student_code: string;
  username?: string;
  full_name: string;
  first_name: string;
  last_name: string;
  email?: string;
  email_masked: string;
  phone_number?: string;
  phone_masked: string;
  auth_provider?: string;
  is_email_verified?: boolean;
  is_phone_verified?: boolean;
  is_active: boolean;
  is_verified: boolean;
  academic_class: string;
  target_exam: string;
  target_year: number | null;
  city: string;
  state: string;
  date_joined: string;
  last_login: string | null;
  has_active_session: boolean;
  enrolled_courses: Array<{
    course_id: string;
    title: string;
    slug: string;
    enrolled_at: string;
  }>;
  stats: {
    test_attempts_count: number;
    dpp_attempts_count: number;
    completed_videos_count: number;
    overall_accuracy: number;
  };
  recent_audit_logs: Array<{
    id: string;
    action: string;
    admin_name: string;
    target_student_code: string;
    metadata: Record<string, unknown>;
    created_at: string;
  }>;
}

interface StudentCoursesPayload {
  tab: 'courses';
  student_id: string;
  enrollments: Array<{
    id: string;
    course_id: string;
    course_title: string;
    course_slug: string;
    status: string;
    enrolled_at: string;
  }>;
  available_courses: Array<{
    id: string;
    title: string;
    slug: string;
    is_free: boolean;
    price: string;
  }>;
}

interface StudentProgressPayload {
  tab: 'progress';
  status: string;
  videos: Array<{
    id: string;
    title: string;
    completion_percent: number;
    watched_seconds: number;
    completed: boolean;
    updated_at: string;
  }>;
  dpps: Array<{
    id: string;
    title: string;
    status: string;
    score: number;
    correct_count: number;
    incorrect_count: number;
    total_questions: number;
    submitted_at: string;
  }>;
}

interface StudentExamsPayload {
  tab: 'exams';
  status: string;
  items: Array<{
    id: string;
    test_id: string;
    test_title: string;
    status: string;
    score: number;
    total_marks: number;
    rank: number | null;
    percentile: number | null;
    accuracy_percentage: number;
    time_taken_seconds: number;
    started_at: string;
    submitted_at: string | null;
  }>;
}

interface StudentPaymentsPayload {
  tab: 'payments';
  status: string;
  items: Array<{
    id: string;
    kind: string;
    title: string;
    amount_rupees: number;
    status: string;
    razorpay_order_id: string;
    razorpay_payment_id: string;
    created_at: string;
  }>;
}

interface StudentActivityPayload {
  tab: 'activity';
  status: string;
  login_summary?: {
    last_login: string | null;
    date_joined: string;
    has_active_session: boolean;
    auth_provider: string;
  };
  items: Array<{
    id: string;
    type: string;
    title: string;
    detail: string;
    timestamp: string;
  }>;
}

interface StudentTabsProps {
  studentId: string;
  overview: StudentOverviewPayload | null;
  onRefreshOverview: () => Promise<void>;
  onFeedback: (type: 'success' | 'error', message: string) => void;
}

export function StudentTabs({
  studentId,
  overview,
  onRefreshOverview,
  onFeedback,
}: StudentTabsProps) {
  const [activeTab, setActiveTab] = useState<StudentTabKey>('overview');
  const [isLoadingTab, setIsLoadingTab] = useState(false);
  const [coursesData, setCoursesData] = useState<StudentCoursesPayload | null>(null);
  const [progressData, setProgressData] = useState<StudentProgressPayload | null>(null);
  const [examsData, setExamsData] = useState<StudentExamsPayload | null>(null);
  const [paymentsData, setPaymentsData] = useState<StudentPaymentsPayload | null>(null);
  const [activityData, setActivityData] = useState<StudentActivityPayload | null>(null);
  const [selectedEnrollCourseId, setSelectedEnrollCourseId] = useState('');
  const [isMutatingCourse, setIsMutatingCourse] = useState(false);

  const loadTabData = useCallback(
    async (tab: StudentTabKey) => {
      if (tab === 'overview') return;
      const cfg = STUDENT_TABS_CONFIG.find((t) => t.key === tab);
      if (!cfg) return;

      setIsLoadingTab(true);
      try {
        const res = await apiClient.get<unknown>(`/admin/students/${studentId}${cfg.endpointSuffix}`);
        if (tab === 'courses') {
          const cData = res as StudentCoursesPayload;
          setCoursesData(cData);
          if (cData.available_courses?.length > 0 && !selectedEnrollCourseId) {
            setSelectedEnrollCourseId(cData.available_courses[0].id);
          }
        } else if (tab === 'progress') {
          setProgressData(res as StudentProgressPayload);
        } else if (tab === 'exams') {
          setExamsData(res as StudentExamsPayload);
        } else if (tab === 'payments') {
          setPaymentsData(res as StudentPaymentsPayload);
        } else if (tab === 'activity') {
          setActivityData(res as StudentActivityPayload);
        }
      } catch (err) {
        onFeedback('error', err instanceof ApiError ? err.message : `Failed to load ${cfg.label} tab.`);
      } finally {
        setIsLoadingTab(false);
      }
    },
    [studentId, onFeedback, selectedEnrollCourseId]
  );

  useEffect(() => {
    if (activeTab !== 'overview') {
      loadTabData(activeTab);
    }
  }, [activeTab, loadTabData]);

  const handleEnroll = async () => {
    if (!selectedEnrollCourseId) return;
    setIsMutatingCourse(true);
    try {
      const res = await apiClient.post<{ message: string }>(`/admin/students/${studentId}/enroll/`, {
        course_id: selectedEnrollCourseId,
      });
      onFeedback('success', res.message || 'Student enrolled.');
      await Promise.all([loadTabData('courses'), onRefreshOverview()]);
    } catch (err) {
      onFeedback('error', err instanceof ApiError ? err.message : 'Failed to enroll student.');
    } finally {
      setIsMutatingCourse(false);
    }
  };

  const handleUnenroll = async (courseId: string) => {
    setIsMutatingCourse(true);
    try {
      const res = await apiClient.post<{ message: string }>(`/admin/students/${studentId}/unenroll/`, {
        course_id: courseId,
      });
      onFeedback('success', res.message || 'Student unenrolled.');
      await Promise.all([loadTabData('courses'), onRefreshOverview()]);
    } catch (err) {
      onFeedback('error', err instanceof ApiError ? err.message : 'Failed to unenroll student.');
    } finally {
      setIsMutatingCourse(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Config-driven Tab Strip */}
      <div className="flex flex-wrap gap-1.5 p-1.5 rounded-xl bg-slate-900 border border-slate-800">
        {STUDENT_TABS_CONFIG.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => setActiveTab(tab.key)}
              className={`px-3.5 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors ${
                isActive
                  ? 'bg-brand-600 text-white shadow'
                  : 'text-slate-400 hover:text-white hover:bg-slate-800/70'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Active Tab Content */}
      {isLoadingTab ? (
        <Card className="p-12 bg-slate-900 border-slate-800 flex items-center justify-center">
          <Loader2 className="w-6 h-6 animate-spin text-brand-400" />
        </Card>
      ) : activeTab === 'overview' && overview ? (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          {/* Profile & Session Card */}
          <Card className="p-5 bg-slate-900 border-slate-800 space-y-4 lg:col-span-2">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <UserIcon className="w-4 h-4 text-brand-400" /> Student Overview
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                <span className="text-slate-400 block">Student ID</span>
                <span className="font-mono font-bold text-white mt-0.5 block">
                  {overview.student_code || 'Unassigned'}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                <span className="text-slate-400 block">Contact Details</span>
                <span className="text-white mt-0.5 block break-all">
                  {overview.email || overview.email_masked || '—'}
                </span>
                <span className="text-slate-300 font-mono text-[11px] block mt-0.5">
                  {overview.phone_number || overview.phone_masked || 'No phone number'}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                <span className="text-slate-400 block">Academic Profile</span>
                <span className="text-white mt-0.5 block">
                  Class {overview.academic_class || '—'} · {overview.target_exam || 'JEE'} ({overview.target_year || '—'})
                </span>
              </div>
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                <span className="text-slate-400 block">Session &amp; Login</span>
                <span className="text-white mt-0.5 block">
                  {overview.has_active_session ? 'Active session online' : 'No active session'} ·{' '}
                  {overview.auth_provider || 'Email / Password'}
                </span>
                <span className="text-slate-400 text-[11px] block">
                  Last login: {overview.last_login ? new Date(overview.last_login).toLocaleString() : 'Never'}
                </span>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1">
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
                <p className="text-[11px] text-slate-400">Enrolled</p>
                <p className="text-lg font-bold text-white">{overview.enrolled_courses.length}</p>
              </div>
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
                <p className="text-[11px] text-slate-400">Tests</p>
                <p className="text-lg font-bold text-white">{overview.stats.test_attempts_count}</p>
              </div>
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
                <p className="text-[11px] text-slate-400">DPPs</p>
                <p className="text-lg font-bold text-white">{overview.stats.dpp_attempts_count}</p>
              </div>
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
                <p className="text-[11px] text-slate-400">DPP Accuracy</p>
                <p className="text-lg font-bold text-emerald-400">{overview.stats.overall_accuracy}%</p>
              </div>
            </div>
          </Card>

          {/* Admin Audit Trail Card */}
          <Card className="p-5 bg-slate-900 border-slate-800 space-y-3">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <Shield className="w-4 h-4 text-amber-400" /> Admin Audit Log
            </h3>
            {overview.recent_audit_logs.length === 0 ? (
              <p className="text-xs text-slate-400 py-6 text-center">No admin actions recorded yet.</p>
            ) : (
              <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                {overview.recent_audit_logs.map((log) => (
                  <div key={log.id} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-white">{log.action.replace(/_/g, ' ')}</span>
                      <span className="text-[10px] text-slate-500">
                        {new Date(log.created_at).toLocaleDateString()}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-400 mt-0.5">By {log.admin_name}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      ) : activeTab === 'courses' ? (
        <Card className="p-5 bg-slate-900 border-slate-800 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-800">
            <div>
              <h3 className="text-sm font-bold text-white">Course Enrollments</h3>
              <p className="text-xs text-slate-400">Manually grant or revoke access to courses.</p>
            </div>
            {coursesData && coursesData.available_courses.length > 0 && (
              <div className="flex items-center gap-2">
                <select
                  value={selectedEnrollCourseId}
                  onChange={(e) => setSelectedEnrollCourseId(e.target.value)}
                  className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-white"
                >
                  {coursesData.available_courses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.title}
                    </option>
                  ))}
                </select>
                <Button
                  size="sm"
                  onClick={handleEnroll}
                  disabled={isMutatingCourse || !selectedEnrollCourseId}
                  className="bg-brand-600 hover:bg-brand-500 text-white gap-1 text-xs"
                >
                  <Plus className="w-3.5 h-3.5" /> Enroll
                </Button>
              </div>
            )}
          </div>

          {!coursesData || coursesData.enrollments.length === 0 ? (
            <p className="text-xs text-slate-400 py-8 text-center">No course enrollments yet.</p>
          ) : (
            <div className="space-y-2">
              {coursesData.enrollments.map((enr) => (
                <div
                  key={enr.id}
                  className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-3"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-white">{enr.course_title}</span>
                      <Badge variant={enr.status === 'ACTIVE' ? 'emerald' : 'slate'}>
                        {enr.status === 'ACTIVE' ? (
                          <span className="flex items-center gap-1">
                            <CheckCircle className="w-3 h-3" /> Active
                          </span>
                        ) : (
                          <span className="flex items-center gap-1">
                            <XCircle className="w-3 h-3" /> {enr.status}
                          </span>
                        )}
                      </Badge>
                    </div>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      Enrolled {new Date(enr.enrolled_at).toLocaleDateString()}
                    </p>
                  </div>
                  {enr.status === 'ACTIVE' && (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={isMutatingCourse}
                      onClick={() => handleUnenroll(enr.course_id)}
                      className="border-rose-500/30 text-rose-300 hover:bg-rose-500/10 text-xs"
                    >
                      Unenroll
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      ) : activeTab === 'progress' ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Card className="p-5 bg-slate-900 border-slate-800 space-y-3">
            <h3 className="text-sm font-bold text-white">Video Progress</h3>
            {!progressData || progressData.videos.length === 0 ? (
              <p className="text-xs text-slate-400 py-6 text-center">No videos watched yet.</p>
            ) : (
              <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
                {progressData.videos.map((v) => (
                  <div key={v.id} className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-semibold text-white truncate">{v.title}</p>
                      <p className="text-[11px] text-slate-400">
                        Watched {Math.round(v.watched_seconds / 60)}m · {new Date(v.updated_at).toLocaleString()}
                      </p>
                    </div>
                    <Badge variant={v.completed ? 'emerald' : 'slate'}>
                      {v.completed ? 'Completed' : `${Math.round(v.completion_percent)}%`}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-5 bg-slate-900 border-slate-800 space-y-3">
            <h3 className="text-sm font-bold text-white">DPP History</h3>
            {!progressData || progressData.dpps.length === 0 ? (
              <p className="text-xs text-slate-400 py-6 text-center">No DPP attempts yet.</p>
            ) : (
              <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
                {progressData.dpps.map((d) => (
                  <div key={d.id} className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-semibold text-white truncate">{d.title}</p>
                      <p className="text-[11px] text-slate-400">
                        {d.correct_count} right · {d.incorrect_count} wrong · {new Date(d.submitted_at).toLocaleString()}
                      </p>
                    </div>
                    <Badge variant={d.status === 'SUBMITTED' ? 'emerald' : 'slate'}>
                      Score {d.score}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      ) : activeTab === 'exams' ? (
        <Card className="p-5 bg-slate-900 border-slate-800 space-y-3">
          <h3 className="text-sm font-bold text-white">Exam Attempts &amp; Rankings</h3>
          {!examsData || examsData.items.length === 0 ? (
            <p className="text-xs text-slate-400 py-8 text-center">No exam attempts recorded yet.</p>
          ) : (
            <div className="space-y-2">
              {examsData.items.map((ex) => (
                <div key={ex.id} className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-semibold text-white">{ex.test_title}</p>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      Started {new Date(ex.started_at).toLocaleString()}
                      {ex.submitted_at ? ` · Submitted ${new Date(ex.submitted_at).toLocaleString()}` : ''}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-emerald-300 font-bold">
                      {ex.score} / {ex.total_marks}
                    </span>
                    {ex.rank !== null && <Badge variant="purple">Rank #{ex.rank}</Badge>}
                    <Badge variant={ex.status === 'SUBMITTED' || ex.status === 'AUTO_SUBMITTED' ? 'emerald' : 'slate'}>
                      {ex.status}
                    </Badge>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      ) : activeTab === 'payments' ? (
        <Card className="p-5 bg-slate-900 border-slate-800 space-y-3">
          <h3 className="text-sm font-bold text-white">Payment &amp; Order Ledger</h3>
          {!paymentsData || paymentsData.items.length === 0 ? (
            <p className="text-xs text-slate-400 py-8 text-center">No payments or orders recorded yet.</p>
          ) : (
            <div className="space-y-2">
              {paymentsData.items.map((p) => (
                <div key={p.id} className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-semibold text-white">
                      {p.title} <span className="text-[10px] text-slate-400 font-mono">[{p.kind}]</span>
                    </p>
                    <p className="text-[11px] text-slate-400 font-mono mt-0.5">
                      {p.razorpay_payment_id || p.razorpay_order_id || 'No gateway ID'} ·{' '}
                      {new Date(p.created_at).toLocaleString()}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-white">₹{p.amount_rupees}</span>
                    <Badge variant={p.status === 'PAID' ? 'emerald' : 'slate'}>{p.status}</Badge>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      ) : (
        <Card className="p-5 bg-slate-900 border-slate-800 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-800">
            <div>
              <h3 className="text-sm font-bold text-white">Login &amp; Activity History</h3>
              <p className="text-xs text-slate-400">
                Auth: {activityData?.login_summary?.auth_provider || overview?.auth_provider || 'Email / Password'} ·
                Last login:{' '}
                {activityData?.login_summary?.last_login
                  ? new Date(activityData.login_summary.last_login).toLocaleString()
                  : 'Never'}
              </p>
            </div>
            <Badge variant={activityData?.login_summary?.has_active_session ? 'emerald' : 'slate'}>
              {activityData?.login_summary?.has_active_session ? 'Active Session Online' : 'Offline'}
            </Badge>
          </div>
          {!activityData || activityData.items.length === 0 ? (
            <p className="text-xs text-slate-400 py-8 text-center">No activity events recorded yet.</p>
          ) : (
            <div className="space-y-2 max-h-[480px] overflow-y-auto pr-1">
              {activityData.items.map((ev) => (
                <div key={ev.id} className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs flex items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <Badge variant="slate" className="text-[10px]">{ev.type}</Badge>
                      <span className="font-semibold text-white">{ev.title}</span>
                    </div>
                    {ev.detail && <p className="text-[11px] text-slate-400 mt-1">{ev.detail}</p>}
                  </div>
                  <span className="text-[11px] text-slate-500 whitespace-nowrap font-mono">
                    {new Date(ev.timestamp).toLocaleString()}
                  </span>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
