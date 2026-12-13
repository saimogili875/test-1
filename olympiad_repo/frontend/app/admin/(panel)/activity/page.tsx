'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  BookOpen,
  Calendar,
  Download,
  GraduationCap,
  Loader2,
  Search,
  ShoppingBag,
  Clock,
  User,
} from 'lucide-react';
import { apiClient, buildApiUrl } from '@/lib/api-client';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';

interface ActivityStudentRow {
  id: string;
  student_code: string;
  full_name: string;
  email_masked: string;
  phone_masked?: string;
  academic_class: string;
  last_login?: string | null;
  visit_count?: number;
  last_visit?: string | null;
}

interface TimelineEntry {
  id: string;
  timestamp: string | null;
  category: string;
  title: string;
  detail: string;
  device: string;
  ip_address: string;
}

interface TimelineResponse {
  student: ActivityStudentRow;
  timeline: TimelineEntry[];
}

type ShortcutKind = 'all' | 'books' | 'courses' | 'tests' | 'purchases';

export default function AdminActivityTrackingPage() {
  const [search, setSearch] = useState('');
  const [activeShortcut, setActiveShortcut] = useState<ShortcutKind>('all');
  const [students, setStudents] = useState<ActivityStudentRow[]>([]);
  const [loadingList, setLoadingList] = useState(true);

  const [selectedStudentId, setSelectedStudentId] = useState<string | null>(null);
  const [timelineData, setTimelineData] = useState<TimelineResponse | null>(null);
  const [loadingTimeline, setLoadingTimeline] = useState(false);
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  const loadStudentList = useCallback(async () => {
    setLoadingList(true);
    try {
      if (activeShortcut === 'all') {
        const qs = new URLSearchParams();
        if (search.trim()) qs.set('search', search.trim());
        const res = await apiClient.get<{ results: ActivityStudentRow[] }>(
          `/admin-panel/activity/students/?${qs.toString()}`
        );
        setStudents(res.results || []);
      } else {
        const res = await apiClient.get<{ results: ActivityStudentRow[] }>(
          `/admin-panel/activity/shortcuts/?kind=${activeShortcut}`
        );
        const q = search.trim().toLowerCase();
        const items = (res.results || []).filter(
          (s) =>
            !q ||
            s.full_name.toLowerCase().includes(q) ||
            s.student_code.toLowerCase().includes(q) ||
            s.email_masked.toLowerCase().includes(q)
        );
        setStudents(items);
      }
    } catch {
      setStudents([]);
    } finally {
      setLoadingList(false);
    }
  }, [activeShortcut, search]);

  useEffect(() => {
    const t = setTimeout(() => {
      loadStudentList();
    }, 200);
    return () => clearTimeout(t);
  }, [loadStudentList]);

  const loadTimeline = useCallback(
    async (uid: string) => {
      setLoadingTimeline(true);
      try {
        const qs = new URLSearchParams();
        if (dateFrom) qs.set('from', dateFrom);
        if (dateTo) qs.set('to', dateTo);
        const res = await apiClient.get<TimelineResponse>(
          `/admin-panel/activity/students/${uid}/timeline/?${qs.toString()}`
        );
        setTimelineData(res);
      } catch {
        setTimelineData(null);
      } finally {
        setLoadingTimeline(false);
      }
    },
    [dateFrom, dateTo]
  );

  useEffect(() => {
    if (selectedStudentId) {
      loadTimeline(selectedStudentId);
    }
  }, [selectedStudentId, loadTimeline]);

  const exportTimelineUrl = selectedStudentId
    ? buildApiUrl(
        `/api/admin-panel/activity/students/${selectedStudentId}/timeline/?export=xlsx${
          dateFrom ? `&from=${encodeURIComponent(dateFrom)}` : ''
        }${dateTo ? `&to=${encodeURIComponent(dateTo)}` : ''}`
      )
    : '';

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-16">
      <div>
        <h1 className="text-2xl font-bold text-white flex items-center gap-2.5">
          <Activity className="w-6 h-6 text-indigo-400" /> Student Activity Tracking
        </h1>
        <p className="text-xs text-slate-400 mt-1">
          Inspect student timelines, page visits, book/course views, purchases, videos watched, and test attempts.
        </p>
      </div>

      {/* Shortcuts Bar beside search */}
      <div className="flex flex-wrap items-center gap-2">
        {[
          { id: 'all' as const, label: 'All Students (By Code)', icon: User },
          { id: 'books' as const, label: 'Who visited Books', icon: BookOpen },
          { id: 'courses' as const, label: 'Who visited Courses', icon: GraduationCap },
          { id: 'tests' as const, label: 'Tests', icon: Clock },
          { id: 'purchases' as const, label: 'Purchases', icon: ShoppingBag },
        ].map((item) => {
          const Icon = item.icon;
          const active = activeShortcut === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveShortcut(item.id)}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-colors ${
                active
                  ? 'bg-indigo-600 text-white'
                  : 'bg-slate-900 border border-slate-800 text-slate-300 hover:text-white'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {item.label}
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* LEFT PANEL: Search + Student List */}
        <Card className="lg:col-span-5 bg-slate-900 border-slate-800 overflow-hidden">
          <div className="p-3.5 border-b border-slate-800">
            <div className="relative">
              <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search name, email, phone, or student code..."
                className="w-full h-9 pl-9 pr-3 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-indigo-500"
              />
            </div>
          </div>

          <div className="max-h-[620px] overflow-y-auto divide-y divide-slate-800/70">
            {loadingList ? (
              <div className="p-8 text-center text-xs text-slate-400">
                <Loader2 className="w-5 h-5 animate-spin mx-auto mb-2 text-indigo-400" /> Loading students...
              </div>
            ) : students.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-400">
                No matching students found.
              </div>
            ) : (
              students.map((s) => {
                const isSelected = selectedStudentId === s.id;
                return (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => setSelectedStudentId(s.id)}
                    className={`w-full text-left p-3.5 transition-colors flex items-center justify-between gap-3 ${
                      isSelected ? 'bg-indigo-950/50 border-l-2 border-indigo-400' : 'hover:bg-slate-800/40'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11px] font-bold text-indigo-400">
                          {s.student_code || 'NO-CODE'}
                        </span>
                        <span className="text-xs font-semibold text-white truncate">{s.full_name}</span>
                      </div>
                      <div className="text-[11px] text-slate-400 truncate mt-0.5">
                        {s.email_masked} {s.academic_class ? `· Class ${s.academic_class}` : ''}
                      </div>
                    </div>
                    {typeof s.visit_count === 'number' && (
                      <div className="text-right shrink-0">
                        <Badge variant="slate" className="text-[10px]">{s.visit_count} visits</Badge>
                        {s.last_visit && (
                          <div className="text-[10px] text-slate-500 mt-0.5">
                            {new Date(s.last_visit).toLocaleDateString()}
                          </div>
                        )}
                      </div>
                    )}
                  </button>
                );
              })
            )}
          </div>
        </Card>

        {/* RIGHT PANEL: Full Student Timeline */}
        <Card className="lg:col-span-7 bg-slate-900 border-slate-800 p-5 space-y-4">
          {!selectedStudentId ? (
            <div className="py-16 text-center text-xs text-slate-400 space-y-2">
              <Activity className="w-8 h-8 text-slate-600 mx-auto" />
              <p>Select a student on the left to inspect their activity timeline.</p>
            </div>
          ) : loadingTimeline ? (
            <div className="py-16 text-center text-xs text-slate-400">
              <Loader2 className="w-6 h-6 animate-spin mx-auto mb-2 text-indigo-400" /> Loading timeline...
            </div>
          ) : !timelineData ? (
            <div className="py-16 text-center text-xs text-rose-400">Failed to load timeline.</div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-800">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-bold text-indigo-400">
                      {timelineData.student.student_code || 'NO-CODE'}
                    </span>
                    <h2 className="text-base font-bold text-white">{timelineData.student.full_name}</h2>
                  </div>
                  <p className="text-xs text-slate-400">{timelineData.student.email_masked}</p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <div className="flex items-center gap-1.5 text-xs">
                    <Calendar className="w-3.5 h-3.5 text-slate-400" />
                    <input
                      type="date"
                      value={dateFrom}
                      onChange={(e) => setDateFrom(e.target.value)}
                      className="h-8 px-2 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200"
                    />
                    <span className="text-slate-500">to</span>
                    <input
                      type="date"
                      value={dateTo}
                      onChange={(e) => setDateTo(e.target.value)}
                      className="h-8 px-2 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200"
                    />
                  </div>
                  <a
                    href={exportTimelineUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold"
                  >
                    <Download className="w-3.5 h-3.5" /> Export Excel
                  </a>
                </div>
              </div>

              <div className="space-y-2.5 max-h-[540px] overflow-y-auto pr-1">
                {timelineData.timeline.length === 0 ? (
                  <p className="text-xs text-slate-400 py-8 text-center">
                    No activity recorded in this date range.
                  </p>
                ) : (
                  timelineData.timeline.map((ev) => (
                    <div
                      key={ev.id}
                      className="p-3 rounded-xl bg-slate-950/70 border border-slate-800 flex items-start justify-between gap-3"
                    >
                      <div className="space-y-0.5 min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <Badge variant="slate" className="text-[10px]">
                            {ev.category}
                          </Badge>
                          <span className="text-xs font-bold text-white">{ev.title}</span>
                        </div>
                        {ev.detail && <div className="text-xs text-slate-300 break-all">{ev.detail}</div>}
                        {(ev.device || ev.ip_address) && (
                          <div className="text-[10px] text-slate-500 truncate">
                            {ev.ip_address ? `IP: ${ev.ip_address} · ` : ''}
                            {ev.device}
                          </div>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-400 whitespace-nowrap shrink-0">
                        {ev.timestamp ? new Date(ev.timestamp).toLocaleString() : '—'}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </>
          )}
        </Card>
      </div>
    </div>
  );
}
