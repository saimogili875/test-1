'use client';

import React, { useState, useEffect, useMemo, useCallback } from 'react';
import { useRouter, useSearchParams, usePathname } from 'next/navigation';
import { apiClient } from '@/lib/api-client';
import { asList } from '@/lib/api-utils';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import {
  Search,
  GraduationCap,
  Users,
  ArrowLeft,
  ChevronRight,
  Loader2,
} from 'lucide-react';

export interface AdminCourse {
  id: string;
  title: string;
  slug?: string;
  subtitle?: string;
  description?: string;
  thumbnail_url?: string;
  exam?: string | null;
  exam_name?: string | null;
  exam_type?: string;
  price?: string | number;
  original_price?: string | number;
  discount_badge?: string;
  is_free?: boolean;
  is_published?: boolean;
  allow_self_enrollment?: boolean;
  classes?: string[];
  classes_names?: string[];
  subjects?: string[];
  subjects_names?: string[];
  enrolled_count: number;
  created_at?: string;
}

export function useAdminCourse() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const paramCourseId = searchParams.get('course');

  const [courses, setCourses] = useState<AdminCourse[]>([]);
  const [courseId, setCourseId] = useState<string | null>(paramCourseId);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  // Fetch courses list
  useEffect(() => {
    let mounted = true;
    async function loadCourses() {
      setIsLoading(true);
      try {
        const res = await apiClient.get<AdminCourse[]>('/admin-panel/courses/');
        const list = asList<AdminCourse>(res);
        if (mounted) {
          setCourses(list);
        }
      } catch (err) {
        console.error('[useAdminCourse] Failed to load courses:', err);
      } finally {
        if (mounted) {
          setIsLoading(false);
        }
      }
    }
    loadCourses();
    return () => {
      mounted = false;
    };
  }, []);

  // Sync courseId with URL & localStorage
  useEffect(() => {
    if (paramCourseId) {
      setCourseId(paramCourseId);
      try {
        localStorage.setItem('admin:lastCourse', paramCourseId);
      } catch {}
    } else {
      try {
        const saved = localStorage.getItem('admin:lastCourse');
        if (saved && courses.length > 0) {
          const match = courses.find((c) => c.id === saved);
          if (match) {
            setCourseId(saved);
            const params = new URLSearchParams(searchParams.toString());
            params.set('course', saved);
            router.replace(`${pathname}?${params.toString()}`);
            return;
          }
        }
      } catch {}
      setCourseId(null);
    }
  }, [paramCourseId, courses, pathname, router, searchParams]);

  const course = useMemo(() => {
    if (!courseId) return null;
    return courses.find((c) => c.id === courseId) || null;
  }, [courses, courseId]);

  const setCourse = useCallback(
    (c: AdminCourse | string) => {
      const id = typeof c === 'string' ? c : c.id;
      setCourseId(id);
      try {
        localStorage.setItem('admin:lastCourse', id);
      } catch {}
      const params = new URLSearchParams(searchParams.toString());
      params.set('course', id);
      router.push(`${pathname}?${params.toString()}`);
    },
    [pathname, router, searchParams]
  );

  const clear = useCallback(() => {
    setCourseId(null);
    try {
      localStorage.removeItem('admin:lastCourse');
    } catch {}
    const params = new URLSearchParams(searchParams.toString());
    params.delete('course');
    const queryString = params.toString();
    router.push(queryString ? `${pathname}?${queryString}` : pathname);
  }, [pathname, router, searchParams]);

  return {
    courseId,
    course,
    courses,
    isLoading,
    setCourse,
    clear,
  };
}

interface CoursePickerProps {
  courses?: AdminCourse[];
  selectedCourseId?: string | null;
  onSelect: (course: AdminCourse) => void;
  title?: string;
  subtitle?: string;
}

export function CoursePicker({
  courses: propCourses,
  selectedCourseId,
  onSelect,
  title = 'Select a Course',
  subtitle = 'Choose a course workspace to view and manage its curriculum sections, materials, and schedules.',
}: CoursePickerProps) {
  const [internalCourses, setInternalCourses] = useState<AdminCourse[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(!propCourses);
  const [searchQuery, setSearchQuery] = useState<string>('');

  useEffect(() => {
    if (propCourses) {
      setInternalCourses(propCourses);
      setIsLoading(false);
      return;
    }

    let mounted = true;
    async function load() {
      setIsLoading(true);
      try {
        const res = await apiClient.get<AdminCourse[]>('/admin-panel/courses/');
        if (mounted) {
          setInternalCourses(asList<AdminCourse>(res));
        }
      } catch (err) {
        console.error('[CoursePicker] Error loading courses:', err);
      } finally {
        if (mounted) {
          setIsLoading(false);
        }
      }
    }
    load();
    return () => {
      mounted = false;
    };
  }, [propCourses]);

  const courses = propCourses || internalCourses;

  const filteredCourses = useMemo(() => {
    if (!searchQuery.trim()) return courses;
    const q = searchQuery.toLowerCase().trim();
    return courses.filter((c) => {
      const matchTitle = c.title.toLowerCase().includes(q);
      const matchExam = (c.exam_name || c.exam_type || '').toLowerCase().includes(q);
      const matchClasses = (c.classes_names || []).some((cls) => cls.toLowerCase().includes(q));
      const matchStatus = (c.is_published ? 'published' : 'draft').includes(q);
      return matchTitle || matchExam || matchClasses || matchStatus;
    });
  }, [courses, searchQuery]);

  return (
    <div className="space-y-6">
      {/* Title & Search Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-slate-100 flex items-center gap-2">
            <GraduationCap className="w-6 h-6 text-amber-400" />
            {title}
          </h2>
          <p className="text-sm text-slate-400 mt-1">{subtitle}</p>
        </div>

        <div className="relative w-full sm:w-72">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            placeholder="Search by title, exam, class..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full bg-slate-900/90 border border-slate-800 rounded-lg pl-9 pr-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-500"
          />
        </div>
      </div>

      {/* Grid of Courses */}
      {isLoading ? (
        <div className="flex items-center justify-center p-16 text-slate-400">
          <Loader2 className="w-6 h-6 animate-spin mr-2 text-amber-400" />
          Loading courses...
        </div>
      ) : filteredCourses.length === 0 ? (
        <Card className="p-12 text-center bg-slate-900/30 border-slate-800">
          <GraduationCap className="w-12 h-12 text-slate-600 mx-auto mb-3" />
          <h3 className="text-base font-semibold text-slate-200">No courses match your query</h3>
          <p className="text-sm text-slate-400 mt-1">Try refining your search terms or create a new course.</p>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {filteredCourses.map((c) => {
            const isSelected = selectedCourseId === c.id;
            return (
              <Card
                key={c.id}
                onClick={() => onSelect(c)}
                className={`group cursor-pointer transition-all duration-200 overflow-hidden border flex flex-col justify-between ${
                  isSelected
                    ? 'bg-amber-950/20 border-amber-500/50 shadow-lg shadow-amber-950/40'
                    : 'bg-slate-900/60 border-slate-800 hover:border-slate-700 hover:bg-slate-900/90 hover:shadow-md'
                }`}
              >
                {/* Image Banner / Fallback */}
                <div className="relative h-32 w-full bg-gradient-to-br from-slate-800 to-slate-950 flex items-center justify-center overflow-hidden border-b border-slate-800/80">
                  {c.thumbnail_url ? (
                    <img
                      src={c.thumbnail_url}
                      alt={c.title}
                      className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                    />
                  ) : (
                    <div className="flex flex-col items-center justify-center text-slate-600 group-hover:text-amber-400 transition-colors">
                      <GraduationCap className="w-10 h-10 mb-1" />
                      <span className="text-xs uppercase tracking-wider font-semibold font-mono">
                        {c.exam_name || c.exam_type?.replace('_', ' ') || 'Course'}
                      </span>
                    </div>
                  )}

                  {/* Badges on Banner */}
                  <div className="absolute top-2.5 left-2.5 flex items-center gap-1.5 flex-wrap">
                    {c.exam_name && (
                      <Badge className="bg-slate-950/80 backdrop-blur-sm text-amber-300 border border-amber-500/30 text-[11px] font-semibold">
                        {c.exam_name}
                      </Badge>
                    )}
                  </div>

                  <div className="absolute top-2.5 right-2.5">
                    <Badge
                      className={`text-[10px] font-semibold backdrop-blur-sm ${
                        c.is_published
                          ? 'bg-emerald-950/80 text-emerald-300 border border-emerald-500/30'
                          : 'bg-amber-950/80 text-amber-300 border border-amber-500/30'
                      }`}
                    >
                      {c.is_published ? 'PUBLISHED' : 'DRAFT'}
                    </Badge>
                  </div>
                </div>

                {/* Card Content */}
                <div className="p-4 space-y-3 flex-1 flex flex-col justify-between">
                  <div className="space-y-1.5">
                    <h3 className="font-bold text-slate-100 group-hover:text-amber-300 transition-colors line-clamp-1 text-base">
                      {c.title}
                    </h3>
                    {c.subtitle && (
                      <p className="text-xs text-slate-400 line-clamp-2 leading-relaxed">{c.subtitle}</p>
                    )}

                    {/* Classes Badges */}
                    {c.classes_names && c.classes_names.length > 0 && (
                      <div className="flex items-center gap-1.5 flex-wrap pt-1">
                        {c.classes_names.map((cls) => (
                          <span
                            key={cls}
                            className="text-[11px] px-2 py-0.5 rounded bg-slate-800/80 text-slate-300 border border-slate-700/60 font-medium"
                          >
                            {cls}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Footer Meta */}
                  <div className="pt-3 border-t border-slate-800/60 flex items-center justify-between text-xs text-slate-400">
                    <div className="flex items-center gap-1 text-brand-400 font-medium">
                      <Users className="w-3.5 h-3.5" />
                      <span>{c.enrolled_count || 0} students</span>
                    </div>

                    <div className="flex items-center gap-1 font-bold text-slate-200">
                      <span>{c.is_free ? 'FREE' : `₹${c.price}`}</span>
                    </div>
                  </div>
                </div>

                {/* Select Button Bar */}
                <div className="px-4 py-2.5 bg-slate-950/50 border-t border-slate-800/60 flex items-center justify-between text-xs text-amber-400 group-hover:bg-amber-500/10 transition-colors">
                  <span className="font-medium">Open Workspace</span>
                  <ChevronRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function CourseHeader({
  course,
  onBack,
  action,
  subtitle,
}: {
  course: AdminCourse;
  onBack: () => void;
  action?: React.ReactNode;
  subtitle?: string;
}) {
  return (
    <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-4 sm:p-5 flex flex-col md:flex-row md:items-center justify-between gap-4 backdrop-blur-sm">
      <div className="flex items-start sm:items-center gap-3">
        <Button
          variant="outline"
          size="sm"
          onClick={onBack}
          className="border-slate-700 bg-slate-950/60 text-slate-300 hover:text-white hover:bg-slate-800 shrink-0"
        >
          <ArrowLeft className="w-4 h-4 mr-1.5" />
          All courses
        </Button>
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="text-lg font-bold text-slate-100 flex items-center gap-2">
              <GraduationCap className="w-5 h-5 text-amber-400" />
              {course.title}
            </h2>
            {course.exam_name && (
              <Badge variant="outline" className="border-amber-500/30 text-amber-400 bg-amber-500/10 text-xs">
                {course.exam_name}
              </Badge>
            )}
            <Badge
              className={`text-xs ${
                course.is_published
                  ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                  : 'bg-amber-500/10 text-amber-400 border border-amber-500/20'
              }`}
            >
              {course.is_published ? 'PUBLISHED' : 'DRAFT'}
            </Badge>
          </div>
          {course.classes_names && course.classes_names.length > 0 && (
            <p className="text-xs text-slate-400 mt-1">
              Classes: {course.classes_names.join(', ')}
              {course.enrolled_count !== undefined && ` · ${course.enrolled_count} students`}
            </p>
          )}
          {subtitle && <p className="text-xs text-slate-400 mt-0.5">{subtitle}</p>}
        </div>
      </div>
      {action && <div className="flex items-center gap-2 shrink-0">{action}</div>}
    </div>
  );
}
