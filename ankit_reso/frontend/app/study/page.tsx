'use client';

import React, { useState, useEffect, useCallback, useMemo } from 'react';
import Link from 'next/link';
import { useActiveCourse } from '@/hooks/use-active-course';
import { CourseSwitcher } from '@/components/courses/CourseSwitcher';
import { apiClient } from '@/lib/api-client';
import { HlsVideoPlayer } from '@/components/video/hls-player';
import {
  FileText,
  Video,
  Award,
  Lock,
  Play,
  CheckCircle2,
  Layers,
  ChevronDown,
  ChevronUp,
  AlertCircle,
  X,
  BookOpen,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { LoadingState } from '@/components/ui/loading-state';

interface VideoInfo {
  id: string;
  source_type: 'YOUTUBE' | 'CLOUD';
  youtube_video_id?: string;
  hls_url?: string;
  title: string;
  duration_seconds?: number;
}

interface ExamInfo {
  id: string;
  title: string;
  duration_minutes: number;
  total_marks: number;
  attempt_url: string;
  result_url: string;
  attempt?: {
    id: string;
    is_completed: boolean;
    score: string;
    rank?: number | null;
  } | null;
}

interface ContentItemData {
  id: string;
  section: string;
  section_type: string;
  title: string;
  description: string;
  order: number;
  is_free_preview: boolean;
  is_locked: boolean;
  lock_reason?: 'not_enrolled' | 'releases_at' | null;
  is_solution_locked: boolean;
  solution_lock_reason?: 'not_enrolled' | 'solution_locked_until' | null;
  subject_id?: string | null;
  subject_name?: string | null;
  academic_class_name?: string | null;
  chapter_id?: string | null;
  chapter_name?: string | null;
  year?: number | null;
  group_label?: string | null;
  is_exam: boolean;
  viewer_mode?: string;
  has_pdf: boolean;
  has_solution_pdf: boolean;
  video_info?: VideoInfo | null;
  exam_info?: ExamInfo | null;
  viewer_url?: string | null;
  solution_viewer_url?: string | null;
  release_at?: string | null;
  solution_release_at?: string | null;
}

interface CourseSectionData {
  id: string;
  section_type: string;
  title: string;
  order: number;
  items: ContentItemData[];
}

interface CourseContentResponse {
  course: {
    id: string;
    title: string;
    slug: string;
    price: string;
    is_free: boolean;
    is_enrolled: boolean;
  };
  sections: CourseSectionData[];
}

const SECTION_TYPE_LABELS: Record<string, string> = {
  ALL: 'All Sections',
  MODULES: 'Modules',
  PRACTICE: 'Practice',
  SHORT_NOTES: 'Short Notes',
  TEST_SERIES: 'Test Series',
  ADVANCED_TEST_SERIES: 'Advanced Test Series',
};

function formatReleaseDate(isoString?: string | null): string {
  if (!isoString) return '';
  const d = new Date(isoString);
  if (isNaN(d.getTime())) return '';
  return d.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function getCountdown(isoString?: string | null): string {
  if (!isoString) return '';
  const diff = new Date(isoString).getTime() - Date.now();
  if (diff <= 0) return 'Available soon';
  const hours = Math.floor(diff / (1000 * 60 * 60));
  const days = Math.floor(hours / 24);
  if (days > 0) return `${days}d ${hours % 24}h remaining`;
  const minutes = Math.floor((diff % (1000 * 60 * 60)) / (1000 * 60));
  return `${hours}h ${minutes}m remaining`;
}

export default function StudyPage() {
  const {
    activeCourse,
    enrolledCourses,
    enrolledCount,
    allCourses,
    setActiveCourse,
    isLoading: isCourseLoading,
  } = useActiveCourse();

  const [courseContent, setCourseContent] = useState<CourseContentResponse | null>(null);
  const [activeSectionType, setActiveSectionType] = useState<string>('ALL');
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Video modal player state
  const [playingVideo, setPlayingVideo] = useState<{
    video: VideoInfo;
    itemTitle: string;
  } | null>(null);

  // Collapsed group state
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({});

  const toggleGroup = (key: string) => {
    setCollapsedGroups((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const fetchContent = useCallback(async () => {
    if (!activeCourse?.id) {
      setCourseContent(null);
      setIsLoading(false);
      return;
    }

    setIsLoading(true);
    setError(null);
    try {
      const data = await apiClient.get<CourseContentResponse>(
        `/course-content/courses/${activeCourse.id}/`
      );
      setCourseContent(data);
    } catch (err: unknown) {
      console.error('[StudyPage] fetchContent error:', err);
      setError('Unable to load course modules and materials. Please try again.');
    } finally {
      setIsLoading(false);
    }
  }, [activeCourse?.id]);

  useEffect(() => {
    if (!isCourseLoading) {
      fetchContent();
    }
  }, [fetchContent, isCourseLoading]);

  // Extract available section types from returned sections
  const availableSectionTypes = useMemo(() => {
    if (!courseContent?.sections) return ['ALL'];
    const types = new Set<string>();
    types.add('ALL');
    courseContent.sections.forEach((s) => {
      if (s.section_type) types.add(s.section_type);
    });
    return Array.from(types);
  }, [courseContent]);

  // Filter sections by selected tab
  const filteredSections = useMemo(() => {
    if (!courseContent?.sections) return [];
    if (activeSectionType === 'ALL') return courseContent.sections;
    return courseContent.sections.filter((s) => s.section_type === activeSectionType);
  }, [courseContent, activeSectionType]);

  // Group items inside sections by Chapter / Group Label / Year
  const groupItems = (items: ContentItemData[]) => {
    const groups: { [key: string]: ContentItemData[] } = {};
    items.forEach((item) => {
      let groupKey = 'General Resources';
      if (item.chapter_name) {
        groupKey = item.subject_name
          ? `${item.academic_class_name ? `${item.academic_class_name} · ` : ''}${item.subject_name} — ${item.chapter_name}`
          : item.chapter_name;
      } else if (item.group_label) {
        groupKey = item.year ? `${item.group_label} (${item.year})` : item.group_label;
      } else if (item.year) {
        groupKey = `Year ${item.year}`;
      }
      if (!groups[groupKey]) {
        groups[groupKey] = [];
      }
      groups[groupKey].push(item);
    });
    return groups;
  };

  const isEnrolled = courseContent?.course?.is_enrolled ?? false;

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 pb-20">
      {/* Top Banner & Course Selector */}
      <div className="bg-slate-900/80 border-b border-slate-800 backdrop-blur-md sticky top-0 z-30">
        <div className="max-w-6xl mx-auto px-4 py-4 sm:px-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <div className="w-8 h-8 rounded-lg bg-blue-500/10 border border-blue-500/20 text-blue-400 flex items-center justify-center">
                  <Layers className="w-4 h-4" />
                </div>
                <h1 className="text-xl sm:text-2xl font-bold text-white tracking-tight">
                  Modules & Notes
                </h1>
              </div>
              <p className="text-xs sm:text-sm text-slate-400 mt-1">
                Curated lecture notes, formula modules, DPPs, and problem sheets for your course.
              </p>
            </div>

            {/* Course Switcher */}
            <div className="shrink-0">
              <CourseSwitcher
                enrolledCourses={enrolledCourses}
                allCourses={allCourses}
                activeCourse={activeCourse}
                onSelectCourse={setActiveCourse}
                enrolledCount={enrolledCount}
              />
            </div>
          </div>

          {/* Section Type Navigation Tabs */}
          {availableSectionTypes.length > 1 && (
            <div className="flex items-center gap-2 overflow-x-auto pt-4 pb-1 scrollbar-none border-t border-slate-800/60 mt-4">
              {availableSectionTypes.map((type) => {
                const label = SECTION_TYPE_LABELS[type] || type.replace('_', ' ');
                const isActive = activeSectionType === type;
                return (
                  <button
                    key={type}
                    onClick={() => setActiveSectionType(type)}
                    className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-all ${
                      isActive
                        ? 'bg-blue-600 text-white shadow-sm shadow-blue-500/30'
                        : 'bg-slate-800/70 text-slate-400 hover:text-slate-200 hover:bg-slate-800'
                    }`}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Main Content Area */}
      <div className="max-w-6xl mx-auto px-4 py-6 sm:px-6">
        {/* Loading State */}
        {isLoading && (
          <div className="py-20 flex justify-center">
            <LoadingState message="Loading modules and study materials..." />
          </div>
        )}

        {/* Error State */}
        {!isLoading && error && (
          <div className="p-6 rounded-2xl bg-rose-500/10 border border-rose-500/20 text-rose-300 flex items-center gap-3 my-6">
            <AlertCircle className="w-6 h-6 shrink-0 text-rose-400" />
            <div className="flex-1 text-sm">{error}</div>
            <Button size="sm" variant="outline" onClick={fetchContent} className="border-rose-500/30 hover:bg-rose-500/20">
              Retry
            </Button>
          </div>
        )}

        {/* No Course Selected or Empty State */}
        {!isLoading && !error && (!activeCourse || !courseContent?.sections?.length) && (
          <div className="text-center py-20 px-4 bg-slate-900/40 border border-slate-800/80 rounded-2xl my-6 max-w-xl mx-auto">
            <div className="w-16 h-16 rounded-2xl bg-slate-800 flex items-center justify-center mx-auto mb-4 text-slate-500">
              <BookOpen className="w-8 h-8" />
            </div>
            <h3 className="text-base font-bold text-slate-200">No Study Modules Available</h3>
            <p className="text-xs sm:text-sm text-slate-400 mt-2 max-w-md mx-auto">
              {!activeCourse
                ? 'You are not enrolled in any active course. Select or explore courses to access curated modules.'
                : 'No published study notes or practice modules are available for this course yet. Check back soon!'}
            </p>
            <div className="mt-5">
              <Link href="/courses">
                <Button className="bg-blue-600 hover:bg-blue-500 text-white gap-2">
                  Explore Courses
                </Button>
              </Link>
            </div>
          </div>
        )}

        {/* Non-enrolled Banner */}
        {!isLoading && courseContent && !isEnrolled && (
          <div className="mb-6 p-4 rounded-xl bg-amber-500/10 border border-amber-500/20 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <Lock className="w-5 h-5 text-amber-400 shrink-0" />
              <div>
                <p className="text-sm font-semibold text-amber-300">
                  Preview Mode — Full Content Locked
                </p>
                <p className="text-xs text-amber-200/70">
                  You are previewing this course. Free preview items are open; enroll to unlock all notes, PDFs, and tests.
                </p>
              </div>
            </div>
            <Link href={`/courses?enroll=${courseContent.course.id}`}>
              <Button size="sm" className="bg-amber-500 hover:bg-amber-600 text-slate-950 font-semibold text-xs shrink-0">
                Enroll Now • ₹{courseContent.course.price}
              </Button>
            </Link>
          </div>
        )}

        {/* Render Sections */}
        {!isLoading && !error && filteredSections.length > 0 && (
          <div className="space-y-8">
            {filteredSections.map((section) => {
              const grouped = groupItems(section.items);
              const groupKeys = Object.keys(grouped);

              return (
                <div key={section.id} className="space-y-4">
                  {/* Section Title */}
                  <div className="flex items-center justify-between pb-2 border-b border-slate-800">
                    <div className="flex items-center gap-2">
                      <span className="w-2 h-2 rounded-full bg-blue-500" />
                      <h2 className="text-base sm:text-lg font-bold text-slate-100">
                        {section.title}
                      </h2>
                      <Badge variant="outline" className="text-[11px] bg-slate-800 text-slate-400 border-slate-700">
                        {section.items.length} {section.items.length === 1 ? 'item' : 'items'}
                      </Badge>
                    </div>
                  </div>

                  {/* Groups */}
                  {groupKeys.length === 0 ? (
                    <p className="text-xs text-slate-500 italic py-2">No items in this section.</p>
                  ) : (
                    groupKeys.map((groupName) => {
                      const isCollapsed = Boolean(collapsedGroups[`${section.id}-${groupName}`]);
                      const itemsInGroup = grouped[groupName];

                      return (
                        <div
                          key={groupName}
                          className="bg-slate-900/60 border border-slate-800/80 rounded-xl overflow-hidden"
                        >
                          {/* Group Header Accordion */}
                          <button
                            type="button"
                            onClick={() => toggleGroup(`${section.id}-${groupName}`)}
                            className="w-full px-4 py-3 bg-slate-900/90 hover:bg-slate-800/60 flex items-center justify-between text-left transition-colors"
                          >
                            <div className="flex items-center gap-2 truncate">
                              <span className="text-xs sm:text-sm font-semibold text-slate-200 truncate">
                                {groupName}
                              </span>
                              <span className="text-[10px] text-slate-400 bg-slate-800 px-2 py-0.5 rounded-full">
                                {itemsInGroup.length}
                              </span>
                            </div>
                            {isCollapsed ? (
                              <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
                            ) : (
                              <ChevronUp className="w-4 h-4 text-slate-400 shrink-0" />
                            )}
                          </button>

                          {/* Items Grid */}
                          {!isCollapsed && (
                            <div className="p-3 sm:p-4 grid grid-cols-1 md:grid-cols-2 gap-3 divide-y sm:divide-y-0 divide-slate-800">
                              {itemsInGroup.map((item) => (
                                <div
                                  key={item.id}
                                  className="bg-slate-950/60 border border-slate-800/60 hover:border-slate-700 rounded-lg p-3 sm:p-4 flex flex-col justify-between gap-3 transition-all"
                                >
                                  {/* Item Header */}
                                  <div>
                                    <div className="flex items-start justify-between gap-2">
                                      <div className="flex items-center gap-2">
                                        {item.has_pdf && (
                                          <div className="w-7 h-7 rounded-md bg-rose-500/10 border border-rose-500/20 text-rose-400 flex items-center justify-center shrink-0">
                                            <FileText className="w-3.5 h-3.5" />
                                          </div>
                                        )}
                                        {item.video_info && (
                                          <div className="w-7 h-7 rounded-md bg-blue-500/10 border border-blue-500/20 text-blue-400 flex items-center justify-center shrink-0">
                                            <Video className="w-3.5 h-3.5" />
                                          </div>
                                        )}
                                        {item.is_exam && (
                                          <div className="w-7 h-7 rounded-md bg-purple-500/10 border border-purple-500/20 text-purple-400 flex items-center justify-center shrink-0">
                                            <Award className="w-3.5 h-3.5" />
                                          </div>
                                        )}
                                        <h4 className="text-xs sm:text-sm font-semibold text-slate-100 line-clamp-1">
                                          {item.title}
                                        </h4>
                                      </div>

                                      {/* Free Preview Badge */}
                                      {item.is_free_preview && (
                                        <Badge className="bg-emerald-500/10 text-emerald-400 border-emerald-500/20 text-[10px] px-1.5 py-0">
                                          Free Preview
                                        </Badge>
                                      )}
                                    </div>

                                    {item.description && (
                                      <p className="text-[11px] sm:text-xs text-slate-400 mt-1 line-clamp-2">
                                        {item.description}
                                      </p>
                                    )}

                                    {/* Lock or Schedule info */}
                                    {item.is_locked && (
                                      <div className="mt-2 text-[11px] flex items-center gap-1.5 text-amber-400/90 bg-amber-500/5 px-2 py-1 rounded border border-amber-500/10">
                                        <Lock className="w-3 h-3 shrink-0" />
                                        {item.lock_reason === 'releases_at' ? (
                                          <span>Unlocks {formatReleaseDate(item.release_at)} ({getCountdown(item.release_at)})</span>
                                        ) : (
                                          <span>Enroll in course to unlock full document</span>
                                        )}
                                      </div>
                                    )}
                                  </div>

                                  {/* Item Actions */}
                                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/40">
                                    {/* PDF Actions */}
                                    {item.has_pdf && (
                                      <div className="flex items-center gap-2 w-full sm:w-auto">
                                        {item.is_locked ? (
                                          <Button
                                            size="sm"
                                            disabled
                                            variant="ghost"
                                            className="text-xs text-slate-500 gap-1.5 h-8 w-full sm:w-auto"
                                          >
                                            <Lock className="w-3.5 h-3.5" />
                                            Document Locked
                                          </Button>
                                        ) : (
                                          <Link href={`/study/view/${item.id}`} className="w-full sm:w-auto">
                                            <Button
                                              size="sm"
                                              className="bg-blue-600 hover:bg-blue-500 text-white text-xs gap-1.5 h-8 w-full sm:w-auto shadow-sm shadow-blue-500/20"
                                            >
                                              <FileText className="w-3.5 h-3.5" />
                                              Read PDF
                                            </Button>
                                          </Link>
                                        )}

                                        {/* Solution PDF Button */}
                                        {item.has_solution_pdf && (
                                          <>
                                            {item.is_solution_locked ? (
                                              <Badge variant="outline" className="text-[10px] text-slate-500 border-slate-800 py-1">
                                                Solution {getCountdown(item.solution_release_at) || 'Locked'}
                                              </Badge>
                                            ) : (
                                              <Link href={`/study/view/${item.id}?solution=1`}>
                                                <Button
                                                  size="sm"
                                                  variant="outline"
                                                  className="border-emerald-500/30 text-emerald-400 hover:bg-emerald-500/10 text-xs gap-1 h-8"
                                                >
                                                  <CheckCircle2 className="w-3.5 h-3.5" />
                                                  Solution
                                                </Button>
                                              </Link>
                                            )}
                                          </>
                                        )}
                                      </div>
                                    )}

                                    {/* Video Action */}
                                    {item.video_info && (
                                      <div>
                                        {item.is_locked ? (
                                          <Button size="sm" disabled variant="ghost" className="text-xs text-slate-500 gap-1 h-8">
                                            <Lock className="w-3.5 h-3.5" />
                                            Video Locked
                                          </Button>
                                        ) : (
                                          <Button
                                            size="sm"
                                            onClick={() => setPlayingVideo({ video: item.video_info!, itemTitle: item.title })}
                                            className="bg-emerald-600 hover:bg-emerald-500 text-white text-xs gap-1.5 h-8 shadow-sm shadow-emerald-500/20"
                                          >
                                            <Play className="w-3.5 h-3.5 fill-current" />
                                            Watch Video
                                          </Button>
                                        )}
                                      </div>
                                    )}

                                    {/* Exam Action */}
                                    {item.exam_info && (
                                      <div>
                                        {item.is_locked ? (
                                          <Button size="sm" disabled variant="ghost" className="text-xs text-slate-500 gap-1 h-8">
                                            <Lock className="w-3.5 h-3.5" />
                                            Exam Locked
                                          </Button>
                                        ) : (
                                          <Link
                                            href={
                                              item.exam_info.attempt?.is_completed && item.exam_info.attempt?.id
                                                ? `/tests/${item.exam_info.attempt.id}/result`
                                                : item.exam_info.attempt_url
                                            }
                                          >
                                            <Button
                                              size="sm"
                                              className="bg-purple-600 hover:bg-purple-500 text-white text-xs gap-1.5 h-8 shadow-sm shadow-purple-500/20"
                                            >
                                              <Award className="w-3.5 h-3.5" />
                                              {item.exam_info.attempt?.is_completed ? 'View Result' : 'Take Exam'}
                                            </Button>
                                          </Link>
                                        )}
                                      </div>
                                    )}
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Video Modal Player */}
      {playingVideo && (
        <div className="fixed inset-0 z-50 bg-black/90 backdrop-blur-md flex flex-col items-center justify-center p-2 sm:p-4">
          <div className="w-full max-w-4xl bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden shadow-2xl flex flex-col">
            <div className="flex items-center justify-between p-3 sm:p-4 bg-slate-950 border-b border-slate-800">
              <div className="flex items-center gap-2 truncate">
                <Video className="w-4 h-4 text-blue-400 shrink-0" />
                <h3 className="text-sm font-bold text-slate-200 truncate">
                  {playingVideo.itemTitle}
                </h3>
              </div>
              <button
                onClick={() => setPlayingVideo(null)}
                className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="aspect-video w-full bg-black">
              {playingVideo.video.source_type === 'YOUTUBE' && playingVideo.video.youtube_video_id ? (
                <iframe
                  className="w-full h-full"
                  src={`https://www.youtube.com/embed/${playingVideo.video.youtube_video_id}?autoplay=1`}
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  allowFullScreen
                />
              ) : (
                <HlsVideoPlayer
                  title={playingVideo.itemTitle}
                  manifestUrl={playingVideo.video.hls_url}
                  videoId={playingVideo.video.id}
                />
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
