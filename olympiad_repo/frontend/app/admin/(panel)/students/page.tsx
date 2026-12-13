'use client';

import React, { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  ChevronLeft,
  ChevronRight,
  Download,
  Eye,
  FileSpreadsheet,
  Loader2,
  Printer,
  Search,
  Users,
  X,
} from 'lucide-react';
import { apiClient, ApiError, buildApiUrl } from '@/lib/api-client';
import { asList } from '@/lib/api-utils';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';

interface StudentRow {
  id: string;
  student_code: string;
  full_name: string;
  first_name: string;
  last_name: string;
  email?: string;
  email_masked: string;
  phone_number?: string;
  phone_masked: string;
  last_login?: string | null;
  ip_address?: string;
  academic_class: string;
  is_active: boolean;
  date_joined: string;
  enrolled_courses: Array<{ course__id: string; course__title: string }>;
}

interface PaginatedStudentsResponse {
  count: number;
  next: string | null;
  previous: string | null;
  results: StudentRow[];
}

interface CourseOption {
  id: string;
  title: string;
}

interface ClassOption {
  id: string;
  name: string;
  slug: string;
}

export default function AdminStudentsDirectoryPage() {
  const router = useRouter();

  const [students, setStudents] = useState<StudentRow[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [courseFilter, setCourseFilter] = useState('');
  const [classFilter, setClassFilter] = useState('');
  const [enrolledFilter, setEnrolledFilter] = useState('');
  const [activeFilter, setActiveFilter] = useState('');

  const [courses, setCourses] = useState<CourseOption[]>([]);
  const [classes, setClasses] = useState<ClassOption[]>([]);

  const [groupByClass, setGroupByClass] = useState(false);
  const [showExportPreview, setShowExportPreview] = useState(false);
  const [previewPage, setPreviewPage] = useState(1);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewCols, setPreviewCols] = useState<Array<{ key: string; label: string }>>([]);
  const [previewRows, setPreviewRows] = useState<Array<Record<string, string>>>([]);
  const [previewCount, setPreviewCount] = useState(0);

  useEffect(() => {
    Promise.all([
      apiClient.get<CourseOption[]>('/admin/courses/').catch(() => []),
      apiClient.get<ClassOption[]>('/admin/classes/').catch(() => []),
    ]).then(([cRes, clsRes]) => {
      setCourses(asList<CourseOption>(cRes));
      setClasses(asList<ClassOption>(clsRes));
    });
  }, []);

  const loadStudents = useCallback(async () => {
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const qs = new URLSearchParams();
      qs.set('page', String(page));
      if (search.trim()) qs.set('search', search.trim());
      if (courseFilter) qs.set('course', courseFilter);
      if (classFilter) qs.set('class', classFilter);
      if (enrolledFilter) qs.set('enrolled', enrolledFilter);
      if (activeFilter) qs.set('active', activeFilter);

      const res = await apiClient.get<PaginatedStudentsResponse>(`/admin/students/?${qs.toString()}`);
      setStudents(res.results || []);
      setTotalCount(res.count || 0);
      setHasNext(Boolean(res.next));
      setHasPrev(Boolean(res.previous));
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to load students.');
    } finally {
      setIsLoading(false);
    }
  }, [page, search, courseFilter, classFilter, enrolledFilter, activeFilter]);

  useEffect(() => {
    const t = setTimeout(() => {
      loadStudents();
    }, 200);
    return () => clearTimeout(t);
  }, [loadStudents]);

  const totalPages = Math.max(1, Math.ceil(totalCount / 25));

  const buildFilterQuery = useCallback(
    (extra: Record<string, string> = {}) => {
      const qs = new URLSearchParams();
      if (search.trim()) qs.set('search', search.trim());
      if (courseFilter) qs.set('course', courseFilter);
      if (classFilter) qs.set('class', classFilter);
      if (enrolledFilter) qs.set('enrolled', enrolledFilter);
      if (activeFilter) qs.set('active', activeFilter);
      Object.entries(extra).forEach(([k, v]) => qs.set(k, v));
      return qs.toString();
    },
    [search, courseFilter, classFilter, enrolledFilter, activeFilter]
  );

  const loadExportPreview = useCallback(
    async (targetPage = previewPage) => {
      setPreviewLoading(true);
      try {
        const query = buildFilterQuery({ page: String(targetPage) });
        const res = await apiClient.get<{
          columns: Array<{ key: string; label: string }>;
          results: Array<Record<string, string>>;
          count: number;
        }>(`/admin/students/export-preview/?${query}`);
        setPreviewCols(res.columns || []);
        setPreviewRows(res.results || []);
        setPreviewCount(res.count || 0);
      } catch (err) {
        setErrorMsg(err instanceof ApiError ? err.message : 'Failed to load export preview.');
      } finally {
        setPreviewLoading(false);
      }
    },
    [buildFilterQuery, previewPage]
  );

  useEffect(() => {
    if (showExportPreview) {
      loadExportPreview(previewPage);
    }
  }, [showExportPreview, previewPage, loadExportPreview]);

  const xlsxUrl = buildApiUrl(
    `/api/admin/students/export/?${buildFilterQuery({
      file_format: 'xlsx',
      group_by_class: groupByClass ? '1' : '0',
    })}`
  );
  const csvUrl = buildApiUrl(`/api/admin/students/export/?${buildFilterQuery({ file_format: 'csv' })}`);

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2.5">
            <Users className="w-6 h-6 text-brand-400" /> Students
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Search by name, email, phone, or Student ID (ANK26-XXXXXX). Click a student to open their workspace.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 bg-slate-900 border border-slate-800 px-2.5 py-1.5 rounded-lg cursor-pointer">
            <input
              type="checkbox"
              checked={groupByClass}
              onChange={(e) => setGroupByClass(e.target.checked)}
              className="rounded border-slate-700"
            />
            One sheet per class
          </label>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              setPreviewPage(1);
              setShowExportPreview(true);
            }}
            className="border-slate-700 text-slate-200 h-8 text-xs"
          >
            <Eye className="w-3.5 h-3.5 mr-1" /> Preview
          </Button>
          <a
            href={xlsxUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 px-3 h-8 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" /> Download Excel
          </a>
          <a
            href={csvUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 px-3 h-8 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold"
          >
            <Download className="w-3.5 h-3.5" /> Download CSV
          </a>
          <Button
            size="sm"
            variant="outline"
            onClick={() => window.print()}
            className="border-slate-700 text-slate-200 h-8 text-xs"
          >
            <Printer className="w-3.5 h-3.5 mr-1" /> Print
          </Button>
          <Badge variant="slate" className="text-xs px-3 py-1">
            {totalCount} total students
          </Badge>
        </div>
      </div>

      {/* Search & Filters */}
      <Card className="p-4 bg-slate-900 border-slate-800 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="relative lg:col-span-2">
          <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setPage(1);
              setSearch(e.target.value);
            }}
            placeholder="Search name, email, phone, or ANK26-..."
            className="w-full pl-9 pr-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white focus:outline-none focus:border-brand-500"
          />
        </div>

        <select
          value={courseFilter}
          onChange={(e) => {
            setPage(1);
            setCourseFilter(e.target.value);
          }}
          className="px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
        >
          <option value="">All Courses</option>
          {courses.map((c) => (
            <option key={c.id} value={c.id}>
              {c.title}
            </option>
          ))}
        </select>

        <select
          value={classFilter}
          onChange={(e) => {
            setPage(1);
            setClassFilter(e.target.value);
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

        <div className="grid grid-cols-2 gap-2">
          <select
            value={enrolledFilter}
            onChange={(e) => {
              setPage(1);
              setEnrolledFilter(e.target.value);
            }}
            className="px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
          >
            <option value="">Enrollment</option>
            <option value="true">Enrolled</option>
            <option value="false">Unenrolled</option>
          </select>

          <select
            value={activeFilter}
            onChange={(e) => {
              setPage(1);
              setActiveFilter(e.target.value);
            }}
            className="px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white"
          >
            <option value="">Status</option>
            <option value="true">Active</option>
            <option value="false">Blocked</option>
          </select>
        </div>
      </Card>

      {errorMsg && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {errorMsg}
        </div>
      )}

      {/* Students Table */}
      <Card className="bg-slate-900 border-slate-800 overflow-hidden">
        {isLoading ? (
          <div className="py-16 flex justify-center text-slate-400">
            <Loader2 className="w-6 h-6 animate-spin text-brand-400" />
          </div>
        ) : students.length === 0 ? (
          <div className="py-16 text-center text-xs text-slate-400">
            No students match your current search or filters.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/70 border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="px-4 py-3 font-semibold">Student ID</th>
                  <th className="px-4 py-3 font-semibold">Name</th>
                  <th className="px-4 py-3 font-semibold">Contact (Email &amp; Phone)</th>
                  <th className="px-4 py-3 font-semibold">Courses</th>
                  <th className="px-4 py-3 font-semibold">Last Login</th>
                  <th className="px-4 py-3 font-semibold">IP Address</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold text-right">Workspace</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {students.map((s) => (
                  <tr
                    key={s.id}
                    onClick={() => router.push(`/admin/students/${s.id}`)}
                    className="hover:bg-slate-800/40 cursor-pointer transition-colors"
                  >
                    <td className="px-4 py-3 font-mono font-semibold text-brand-300 whitespace-nowrap">
                      {s.student_code || '—'}
                    </td>
                    <td className="px-4 py-3 text-white font-medium">
                      {s.full_name}
                    </td>
                    <td className="px-4 py-3 text-slate-300">
                      <div className="font-medium text-slate-200">{s.email || s.email_masked || '—'}</div>
                      <div className="text-[11px] font-mono text-slate-400">
                        {s.phone_number || s.phone_masked || 'No phone'}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-slate-300">
                      {s.enrolled_courses.length === 0 ? (
                        <span className="text-slate-500">None</span>
                      ) : (
                        <span>
                          {s.enrolled_courses.slice(0, 2).map((c) => c.course__title).join(', ')}
                          {s.enrolled_courses.length > 2 ? ` +${s.enrolled_courses.length - 2}` : ''}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-400 whitespace-nowrap">
                      {s.last_login ? new Date(s.last_login).toLocaleString() : 'Never'}
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-300 whitespace-nowrap">
                      {s.ip_address || '—'}
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={s.is_active ? 'emerald' : 'rose'}>
                        {s.is_active ? 'Active' : 'Blocked'}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                      <Link
                        href={`/admin/students/${s.id}`}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-medium"
                      >
                        <Eye className="w-3.5 h-3.5" /> Open
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Footer (page size 25) */}
        <div className="px-4 py-3 border-t border-slate-800 flex items-center justify-between text-xs text-slate-400">
          <span>
            Page {page} of {totalPages}
          </span>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={!hasPrev || isLoading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="border-slate-800 text-slate-200 h-8 px-2.5"
            >
              <ChevronLeft className="w-4 h-4" /> Prev
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={!hasNext || isLoading}
              onClick={() => setPage((p) => p + 1)}
              className="border-slate-800 text-slate-200 h-8 px-2.5"
            >
              Next <ChevronRight className="w-4 h-4" />
            </Button>
          </div>
        </div>
      </Card>

      {/* Export Preview Panel (matches exact export columns and rows) */}
      {showExportPreview && (
        <Card className="bg-slate-900 border-slate-800 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-bold text-white">
                Export Preview ({previewCount} matching students)
              </h2>
              <p className="text-[11px] text-slate-400">
                Showing exact columns and rows that will be written to Excel / CSV.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowExportPreview(false)}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {previewLoading ? (
            <div className="p-8 text-center text-xs text-slate-400">
              <Loader2 className="w-5 h-5 animate-spin mx-auto mb-2 text-indigo-400" /> Loading preview...
            </div>
          ) : (
            <div className="overflow-x-auto max-h-[420px]">
              <table className="w-full text-left text-[11px] border-collapse">
                <thead className="bg-slate-950 text-slate-300 sticky top-0">
                  <tr>
                    {previewCols.map((c) => (
                      <th key={c.key} className="px-3 py-2 border-b border-slate-800 whitespace-nowrap font-bold">
                        {c.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {previewRows.map((row, rIdx) => (
                    <tr key={rIdx} className="hover:bg-slate-800/30">
                      {previewCols.map((c) => (
                        <td key={c.key} className="px-3 py-2 text-slate-200 whitespace-nowrap">
                          {row[c.key] || '—'}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="px-4 py-2.5 border-t border-slate-800 flex items-center justify-between text-xs text-slate-400">
            <span>
              Page {previewPage} of {Math.max(1, Math.ceil(previewCount / 25))}
            </span>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={previewPage <= 1 || previewLoading}
                onClick={() => setPreviewPage((p) => Math.max(1, p - 1))}
                className="border-slate-800 text-slate-200 h-7 px-2"
              >
                Prev
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={previewPage * 25 >= previewCount || previewLoading}
                onClick={() => setPreviewPage((p) => p + 1)}
                className="border-slate-800 text-slate-200 h-7 px-2"
              >
                Next
              </Button>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
