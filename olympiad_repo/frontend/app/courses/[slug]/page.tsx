'use client';

import React, { useEffect, useState, useCallback, use } from 'react';
import Link from 'next/link';
import {
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  CreditCard,
  Eye,
  FileText,
  GraduationCap,
  HelpCircle,
  Layers,
  Loader2,
  Lock,
  Play,
  Video,
  X,
} from 'lucide-react';
import { apiClient, ApiError } from '@/lib/api-client';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/hooks/use-auth';
import { useEnrollment } from '@/hooks/use-enrollment';
import { EnrollmentModal } from '@/components/home/enrollment-modal';
import { SecureDocumentViewer } from '@/components/viewer/SecureDocumentViewer';
import { HlsVideoPlayer } from '@/components/video/hls-player';
import { MathText } from '@/components/ui/math-text';
import { ContentWatermarkOverlay } from '@/components/ui/ContentWatermarkOverlay';

interface ModuleOrNoteStudentItem {
  id: string;
  title: string;
  description: string;
  is_free_preview: boolean;
  is_locked: boolean;
  lock_reason?: 'not_enrolled' | 'releases_at' | null;
  has_pdf: boolean;
  viewer_url?: string | null;
}

interface LectureStudentItem {
  id: string;
  lecture_number: number;
  title: string;
  description: string;
  duration_seconds: number;
  is_locked: boolean;
  lock_reason?: 'not_enrolled' | null;
  has_video: boolean;
  video_source_type?: string | null;
}

interface DPPStudentItem {
  id: string;
  dpp_number: number;
  title: string;
  description: string;
  duration_minutes: number;
  questions_count: number;
  is_locked: boolean;
  lock_reason?: 'not_enrolled' | null;
  is_downloadable: boolean;
}

interface TreeChapter {
  id: string;
  name: string;
  slug: string;
  order: number;
  modules: ModuleOrNoteStudentItem[];
  lectures: LectureStudentItem[];
  dpps: DPPStudentItem[];
  short_notes: ModuleOrNoteStudentItem[];
}

interface TreeSubject {
  id: number;
  name: string;
  slug: string;
  chapters: TreeChapter[];
}

interface TreeClass {
  id: string;
  name: string;
  slug: string;
  code: string;
  subjects: TreeSubject[];
}

interface CourseContentPayload {
  course: {
    id: string;
    title: string;
    slug: string;
    subtitle?: string;
    description?: string;
    thumbnail_url?: string;
    exam_type?: string;
    price: string;
    original_price?: string | null;
    is_free: boolean;
    allow_self_enrollment: boolean;
    is_enrolled: boolean;
  };
  hierarchy_tree: TreeClass[];
}

interface LecturePlaybackPayload {
  video_id?: string;
  manifest_url?: string;
  fallback_url?: string;
  vtt_url?: string;
  poster_url?: string;
  youtube_video_id?: string;
  status?: string;
  playback_state?: string;
  error_message?: string;
  last_position_seconds?: number;
}

interface DPPQuestionItem {
  id: string;
  question_text?: string;
  questionText?: string;
  question_type?: 'SINGLE' | 'MULTIPLE' | 'NUMERICAL' | 'multi_part_numerical' | 'symbolic_numerical';
  multi_part_labels?: string[];
  question_image_url?: string | null;
  options: Array<{ id: string; option_text?: string; text?: string; image_url?: string | null }>;
}

interface DPPQuestionsResponse {
  title: string;
  watermark_text?: string;
  questions: DPPQuestionItem[];
}

interface DPPSubmitResult {
  score: number;
  total_marks: number;
  correct: number;
  wrong: number;
  solutions?: Record<string, { correctAnswerId?: string; correctOptions?: string[]; explanation?: string }>;
}

type ChapterTab = 'MODULES' | 'LECTURES' | 'DPP' | 'SHORT_NOTES';

export default function StudentCourseDetailPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = use(params);
  const { isAuthenticated } = useAuth();
  const { enroll } = useEnrollment();

  const [data, setData] = useState<CourseContentPayload | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  const [selectedClassId, setSelectedClassId] = useState<string>('');
  const [selectedSubjectId, setSelectedSubjectId] = useState<number | null>(null);
  const [selectedChapterId, setSelectedChapterId] = useState<string>('');
  const [activeTab, setActiveTab] = useState<ChapterTab>('LECTURES');

  // Modals: Enroll / Payment, Secure PDF Viewer, Video Player, Interactive DPP
  const [isEnrollModalOpen, setIsEnrollModalOpen] = useState(false);
  const [isEnrollingFree, setIsEnrollingFree] = useState(false);

  const [viewerItem, setViewerItem] = useState<ModuleOrNoteStudentItem | null>(null);

  const [playingLecture, setPlayingLecture] = useState<LectureStudentItem | null>(null);
  const [playback, setPlayback] = useState<LecturePlaybackPayload | null>(null);
  const [isLoadingPlayback, setIsLoadingPlayback] = useState(false);

  const [activeDpp, setActiveDpp] = useState<DPPStudentItem | null>(null);
  const [dppQuestions, setDppQuestions] = useState<DPPQuestionItem[]>([]);
  const [dppWatermark, setDppWatermark] = useState<string>('');
  const [dppAnswers, setDppAnswers] = useState<Record<string, string | string[]>>({});
  const [dppResult, setDppResult] = useState<DPPSubmitResult | null>(null);
  const [isLoadingDpp, setIsLoadingDpp] = useState(false);
  const [isSubmittingDpp, setIsSubmittingDpp] = useState(false);
  const [courseExams, setCourseExams] = useState<
    Array<{
      id: string;
      title: string;
      test_type: string;
      duration_minutes: number;
      total_marks: number;
      state: string;
      attempt?: { id: string; score: number } | null;
    }>
  >([]);

  const loadCourse = useCallback(async () => {
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.get<CourseContentPayload>(`/course-content/courses/${slug}/`);
      setData(res);

      const classes = res.hierarchy_tree || [];
      if (classes.length > 0) {
        const firstCls = classes[0];
        setSelectedClassId((prev) => prev || firstCls.id);
        const firstSubj = firstCls.subjects[0] || null;
        if (firstSubj) {
          setSelectedSubjectId((prev) => prev || firstSubj.id);
          const firstChap = firstSubj.chapters[0];
          if (firstChap) {
            setSelectedChapterId((prev) => prev || firstChap.id);
          }
        }
      }
      if (res.course?.id && isAuthenticated && res.course.is_enrolled) {
        apiClient
          .get<{ present?: typeof courseExams; upcoming?: typeof courseExams; completed?: typeof courseExams }>(
            `/tests/exams/?course=${res.course.id}`
          )
          .then((exData) => {
            const merged = [
              ...(exData?.present || []),
              ...(exData?.upcoming || []),
              ...(exData?.completed || []),
            ];
            setCourseExams(merged);
          })
          .catch(() => setCourseExams([]));
      } else {
        setCourseExams([]);
      }
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to load course details.');
    } finally {
      setIsLoading(false);
    }
  }, [slug, isAuthenticated]);

  useEffect(() => {
    loadCourse();
  }, [loadCourse]);

  const handleEnrollOrPay = async () => {
    if (!data?.course) return;
    if (!isAuthenticated) {
      window.location.href = `/sign-in?redirect_url=${encodeURIComponent(`/courses/${slug}`)}`;
      return;
    }
    const course = data.course;
    const isFree = Number(course.price) <= 0;
    if (isFree) {
      if (!course.allow_self_enrollment) {
        setFeedback({
          type: 'error',
          message: 'Direct self-enrollment is disabled for this course. Please contact administration to enroll manually.',
        });
        return;
      }
      setIsEnrollingFree(true);
      try {
        const res = await enroll(course.id);
        if (res.success) {
          setFeedback({ type: 'success', message: `Enrolled in "${course.title}"!` });
          await loadCourse();
          return;
        }
    } catch (err) {
        setFeedback({ type: 'error', message: err instanceof Error ? err.message : 'Enrollment failed.' });
      } finally {
        setIsEnrollingFree(false);
      }
      return;
    }
    setIsEnrollModalOpen(true);
  };

  const handleOpenLecture = async (lec: LectureStudentItem) => {
    if (lec.is_locked) {
      handleEnrollOrPay();
      return;
    }
    setPlayingLecture(lec);
    setPlayback(null);
    setIsLoadingPlayback(true);
    try {
      const res = await apiClient.get<LecturePlaybackPayload>(`/content/lectures/${lec.id}/playback/`);
      const isPendingProcessing =
        res.playback_state === 'processing' ||
        res.status === 'QUEUED' ||
        res.status === 'UPLOADED' ||
        res.status === 'PROCESSING';
      setPlayback({
        ...res,
        manifest_url: res.manifest_url || (!isPendingProcessing ? res.fallback_url : undefined),
      });
    } catch (err) {
      setFeedback({ type: 'error', message: err instanceof ApiError ? err.message : 'Could not load video.' });
      setPlayingLecture(null);
    } finally {
      setIsLoadingPlayback(false);
    }
  };

  const handleOpenDpp = async (dpp: DPPStudentItem) => {
    if (dpp.is_locked) {
      handleEnrollOrPay();
      return;
    }
    setActiveDpp(dpp);
    setDppQuestions([]);
    setDppAnswers({});
    setDppResult(null);
    setIsLoadingDpp(true);
    try {
      const res = await apiClient.get<DPPQuestionsResponse>(`/questions/dpps/${dpp.id}/questions/`);
      setDppQuestions(res.questions || []);
      setDppWatermark(res.watermark_text || '');
    } catch (err) {
      setFeedback({ type: 'error', message: err instanceof ApiError ? err.message : 'Could not load DPP questions.' });
      setActiveDpp(null);
    } finally {
      setIsLoadingDpp(false);
    }
  };

  const handleSubmitDpp = async () => {
    if (!activeDpp) return;
    setIsSubmittingDpp(true);
    try {
      const res = await apiClient.post<DPPSubmitResult>(`/questions/dpps/${activeDpp.id}/submit/`, {
        answers: dppAnswers,
      });
      setDppResult(res);
    } catch (err) {
      setFeedback({ type: 'error', message: err instanceof ApiError ? err.message : 'Could not submit DPP.' });
    } finally {
      setIsSubmittingDpp(false);
    }
  };

  if (isLoading) {
    return (
      <div className="py-20 flex items-center justify-center text-slate-400">
        <Loader2 className="w-7 h-7 animate-spin text-brand-500" />
      </div>
    );
  }

  if (errorMsg || !data) {
    return (
      <div className="max-w-3xl mx-auto py-16 px-4 text-center space-y-4">
        <p className="text-sm text-rose-400">{errorMsg || 'Course not found.'}</p>
        <Link href="/courses" className="text-xs text-brand-400 underline">
          Back to Courses
        </Link>
      </div>
    );
  }

  const { course, hierarchy_tree } = data;
  const isFree = Number(course.price) <= 0;
  const activeClass = hierarchy_tree.find((c) => c.id === selectedClassId) || hierarchy_tree[0] || null;
  const activeSubjects = activeClass?.subjects || [];
  const activeSubject = activeSubjects.find((s) => s.id === selectedSubjectId) || activeSubjects[0] || null;
  const activeChapters = activeSubject?.chapters || [];
  const activeChapter = activeChapters.find((ch) => ch.id === selectedChapterId) || activeChapters[0] || null;

  return (
    <div className="max-w-6xl mx-auto py-6 px-4 space-y-6 pb-16">
      <div className="flex items-center justify-between gap-3">
        <Link
          href="/courses"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-400 hover:text-white"
        >
          <ArrowLeft className="w-4 h-4" /> Back to Courses
        </Link>
      </div>

      {/* Course Header Card */}
      <Card className="p-6 bg-slate-900 border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            {course.exam_type && (
              <Badge className="bg-brand-600 text-white text-[11px]">{course.exam_type.replace(/_/g, ' ')}</Badge>
            )}
            <Badge
              className={
                course.is_enrolled
                  ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                  : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
              }
            >
              {course.is_enrolled ? 'Enrolled · Full Access' : isFree ? 'Free Course' : `₹${course.price}`}
            </Badge>
          </div>
          <h1 className="text-2xl font-black text-white flex items-center gap-2">
            <GraduationCap className="w-6 h-6 text-brand-400 shrink-0" />
            <span>{course.title}</span>
          </h1>
          {course.subtitle && <p className="text-sm text-slate-400">{course.subtitle}</p>}
        </div>

        {!course.is_enrolled && (
          <Button
            onClick={handleEnrollOrPay}
            disabled={isEnrollingFree}
            className="bg-brand-600 hover:bg-brand-500 text-white font-bold gap-2 shrink-0"
          >
            <CreditCard className="w-4 h-4" />
            {isFree ? (isEnrollingFree ? 'Enrolling...' : 'Enroll Free to Unlock') : `Enroll / Pay ₹${course.price}`}
          </Button>
        )}
      </Card>

      {feedback && (
        <div
          className={`p-3.5 rounded-xl border text-xs flex items-center justify-between ${
            feedback.type === 'success'
              ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
              : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
          }`}
        >
          <span>{feedback.message}</span>
          <button type="button" onClick={() => setFeedback(null)}>✕</button>
        </div>
      )}

      {/* Class -> Subject -> Chapter Hierarchy + 4 Content Kinds */}
      {hierarchy_tree.length === 0 ? (
        <Card className="p-10 text-center bg-slate-900 border-slate-800 text-sm text-slate-400">
          Syllabus chapters are being prepared for this course.
        </Card>
      ) : (
        <div className="space-y-5">
          {/* Classes Bar */}
          <div className="flex flex-wrap gap-2">
            {hierarchy_tree.map((cls) => (
              <button
                key={cls.id}
                type="button"
                onClick={() => {
                  setSelectedClassId(cls.id);
                  const s = cls.subjects[0];
                  setSelectedSubjectId(s ? s.id : null);
                  setSelectedChapterId(s?.chapters[0]?.id || '');
                }}
                className={`px-3.5 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 border transition-all ${
                  activeClass?.id === cls.id
                    ? 'bg-brand-600 border-brand-500 text-white'
                    : 'bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-700'
                }`}
              >
                <Layers className="w-3.5 h-3.5" />
                <span>{cls.name}</span>
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Left: Subjects & Chapters */}
            <Card className="lg:col-span-4 p-4 bg-slate-900 border-slate-800 space-y-4 h-fit">
              <div className="flex flex-wrap gap-1.5">
                {activeSubjects.map((subj) => (
                  <button
                    key={subj.id}
                    type="button"
                    onClick={() => {
                      setSelectedSubjectId(subj.id);
                      setSelectedChapterId(subj.chapters[0]?.id || '');
                    }}
                    className={`px-3 py-1.5 rounded-lg text-xs font-semibold border ${
                      activeSubject?.id === subj.id
                        ? 'bg-emerald-600/20 border-emerald-500/50 text-emerald-300'
                        : 'bg-slate-950 border-slate-800 text-slate-400 hover:text-white'
                    }`}
                  >
                    {subj.name}
                  </button>
                ))}
              </div>

              <div className="space-y-1.5">
                <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">Chapters</p>
                {activeChapters.length === 0 ? (
                  <p className="text-xs text-slate-500 py-4">No chapters in this subject yet.</p>
                ) : (
                  activeChapters.map((ch) => (
                    <button
                      key={ch.id}
                      type="button"
                      onClick={() => setSelectedChapterId(ch.id)}
                      className={`w-full px-3 py-2.5 rounded-xl text-xs text-left flex items-center justify-between gap-2 border transition-all ${
                        activeChapter?.id === ch.id
                          ? 'bg-brand-500/20 border-brand-500/50 text-white font-semibold'
                          : 'bg-slate-950 border-slate-800 text-slate-300 hover:border-slate-700'
                      }`}
                    >
                      <span className="truncate">{ch.name}</span>
                      <span className="text-[10px] text-slate-500 font-mono">
                        {ch.modules.length + ch.lectures.length + ch.dpps.length + ch.short_notes.length}
                      </span>
                    </button>
                  ))
                )}
              </div>
            </Card>

            {/* Right: 4 Content Kinds for Selected Chapter */}
            <Card className="lg:col-span-8 p-5 bg-slate-900 border-slate-800 space-y-4">
              {!activeChapter ? (
                <p className="text-xs text-slate-400 py-10 text-center">Select a chapter on the left.</p>
              ) : (
                <>
                  <div>
                    <p className="text-[11px] text-brand-400 font-semibold">
                      {activeClass?.name} &gt; {activeSubject?.name}
                    </p>
                    <h2 className="text-lg font-bold text-white">{activeChapter.name}</h2>
                  </div>

                  {/* 4 Kinds Tabs */}
                  <div className="flex flex-wrap gap-1.5 p-1 rounded-xl bg-slate-950 border border-slate-800">
                    {(
                      [
                        { id: 'LECTURES', label: `Lectures (${activeChapter.lectures.length})`, icon: Video },
                        { id: 'MODULES', label: `Modules (${activeChapter.modules.length})`, icon: FileText },
                        { id: 'SHORT_NOTES', label: `Short Notes (${activeChapter.short_notes.length})`, icon: BookOpen },
                        { id: 'DPP', label: `DPP (${activeChapter.dpps.length})`, icon: HelpCircle },
                      ] as const
                    ).map((tab) => {
                      const Icon = tab.icon;
                      return (
                        <button
                          key={tab.id}
                          type="button"
                          onClick={() => setActiveTab(tab.id)}
                          className={`flex-1 min-w-[110px] px-3 py-2 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-all ${
                            activeTab === tab.id ? 'bg-brand-600 text-white shadow' : 'text-slate-400 hover:text-white'
                          }`}
                        >
                          <Icon className="w-3.5 h-3.5" />
                          <span>{tab.label}</span>
                        </button>
                      );
                    })}
                  </div>

                  {/* MODULES / SHORT NOTES */}
                  {(activeTab === 'MODULES' || activeTab === 'SHORT_NOTES') &&
                    (() => {
                      const items = activeTab === 'MODULES' ? activeChapter.modules : activeChapter.short_notes;
                      if (items.length === 0) {
                        return (
                          <p className="text-xs text-slate-400 py-8 text-center">
                            No {activeTab === 'MODULES' ? 'Modules' : 'Short Notes'} available in this chapter yet.
                          </p>
                        );
                      }
                      return (
                        <div className="space-y-2.5">
                          {items.map((item) => (
                            <div
                              key={item.id}
                              className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                            >
                              <div className="flex-1 min-w-0">
                                <div className="flex items-start sm:items-center gap-2 flex-wrap">
                                  {item.is_locked ? (
                                    <Lock className="w-4 h-4 text-amber-400 shrink-0 mt-0.5 sm:mt-0" />
                                  ) : (
                                    <FileText className="w-4 h-4 text-brand-400 shrink-0 mt-0.5 sm:mt-0" />
                                  )}
                                  <span className="text-sm font-semibold text-white break-words">{item.title}</span>
                                  {item.is_free_preview && (
                                    <Badge className="bg-emerald-500/15 text-emerald-300 border-emerald-500/30 text-[10px] shrink-0">
                                      Free Preview
                                    </Badge>
                                  )}
                                </div>
                                <p className="text-[11px] text-slate-500 mt-0.5">
                                  Protected view-only PDF (non-downloadable)
                                </p>
                              </div>

                              {item.is_locked ? (
                                <Button
                                  size="sm"
                                  onClick={handleEnrollOrPay}
                                  className="bg-amber-600 hover:bg-amber-500 text-white text-xs gap-1.5 shrink-0 self-end sm:self-center"
                                >
                                  <Lock className="w-3.5 h-3.5" />
                                  {isFree ? 'Enroll Free to Unlock' : `Pay ₹${course.price} to Unlock`}
                                </Button>
                              ) : (
                                <Button
                                  size="sm"
                                  onClick={() => setViewerItem(item)}
                                  className="bg-brand-600 hover:bg-brand-500 text-white text-xs gap-1.5 shrink-0 self-end sm:self-center"
                                >
                                  <Eye className="w-3.5 h-3.5" /> View Protected PDF
                                </Button>
                              )}
                            </div>
                          ))}
                        </div>
                      );
                    })()}

                  {/* LECTURES */}
                  {activeTab === 'LECTURES' &&
                    (activeChapter.lectures.length === 0 ? (
                      <p className="text-xs text-slate-400 py-8 text-center">No lectures in this chapter yet.</p>
                    ) : (
                      <div className="space-y-2.5">
                        {activeChapter.lectures.map((lec) => (
                          <div
                            key={lec.id}
                            className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                          >
                            <div className="flex-1 min-w-0">
                              <div className="flex items-start sm:items-center gap-2">
                                {lec.is_locked ? (
                                  <Lock className="w-4 h-4 text-amber-400 shrink-0 mt-0.5 sm:mt-0" />
                                ) : (
                                  <Video className="w-4 h-4 text-indigo-400 shrink-0 mt-0.5 sm:mt-0" />
                                )}
                                <span className="text-sm font-semibold text-white break-words">
                                  Lecture {lec.lecture_number}: {lec.title}
                                </span>
                              </div>
                              {lec.description && <p className="text-[11px] text-slate-500 mt-0.5">{lec.description}</p>}
                            </div>

                            {lec.is_locked ? (
                              <Button
                                size="sm"
                                onClick={handleEnrollOrPay}
                                className="bg-amber-600 hover:bg-amber-500 text-white text-xs gap-1.5 shrink-0 self-end sm:self-center"
                              >
                                <Lock className="w-3.5 h-3.5" />
                                {isFree ? 'Enroll Free' : `Pay ₹${course.price}`}
                              </Button>
                            ) : (
                              <Button
                                size="sm"
                                onClick={() => handleOpenLecture(lec)}
                                className="bg-indigo-600 hover:bg-indigo-500 text-white text-xs gap-1.5 shrink-0 self-end sm:self-center"
                              >
                                <Play className="w-3.5 h-3.5 fill-current" /> Watch Lecture
                              </Button>
                            )}
                          </div>
                        ))}
                      </div>
                    ))}

                  {/* INTERACTIVE DPP */}
                  {activeTab === 'DPP' &&
                    (activeChapter.dpps.length === 0 ? (
                      <p className="text-xs text-slate-400 py-8 text-center">No DPPs in this chapter yet.</p>
                    ) : (
                      <div className="space-y-2.5">
                        {activeChapter.dpps.map((dpp) => (
                          <div
                            key={dpp.id}
                            className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                          >
                            <div className="flex-1 min-w-0">
                              <div className="flex items-start sm:items-center gap-2 flex-wrap">
                                {dpp.is_locked ? (
                                  <Lock className="w-4 h-4 text-amber-400 shrink-0 mt-0.5 sm:mt-0" />
                                ) : (
                                  <HelpCircle className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5 sm:mt-0" />
                                )}
                                <span className="text-sm font-semibold text-white break-words">
                                  DPP #{dpp.dpp_number}: {dpp.title}
                                </span>
                                <Badge variant="outline" className="text-[10px] border-emerald-500/30 text-emerald-300 shrink-0">
                                  {dpp.questions_count} Questions · Interactive
                                </Badge>
                              </div>
                              <p className="text-[11px] text-slate-500 mt-0.5">{dpp.duration_minutes} mins · Question-by-question practice</p>
                            </div>

                            {dpp.is_locked ? (
                              <Button
                                size="sm"
                                onClick={handleEnrollOrPay}
                                className="bg-amber-600 hover:bg-amber-500 text-white text-xs gap-1.5 shrink-0 self-end sm:self-center"
                              >
                                <Lock className="w-3.5 h-3.5" />
                                {isFree ? 'Enroll Free' : `Pay ₹${course.price}`}
                              </Button>
                            ) : (
                              <Button
                                size="sm"
                                onClick={() => handleOpenDpp(dpp)}
                                className="bg-emerald-600 hover:bg-emerald-500 text-white text-xs gap-1.5 shrink-0 self-end sm:self-center"
                              >
                                <CheckCircle2 className="w-3.5 h-3.5" /> Solve DPP
                              </Button>
                            )}
                          </div>
                        ))}
                      </div>
                    ))}
                </>
              )}
            </Card>
          </div>

          {courseExams.length > 0 && (
            <Card className="p-4 bg-slate-900/70 border-slate-800 space-y-3">
              <div className="flex items-center justify-between gap-3">
                <h3 className="text-sm font-bold text-white flex items-center gap-2">
                  <HelpCircle className="w-4 h-4 text-indigo-400" />
                  <span>Course Exams &amp; Tests ({courseExams.length})</span>
                </h3>
                <Link href="/exams" className="text-xs text-brand-400 hover:underline font-semibold shrink-0">
                  View All Exams &rarr;
                </Link>
              </div>
              <div className="space-y-2">
                {courseExams.map((ex) => (
                  <div
                    key={ex.id}
                    className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-white truncate">{ex.title}</p>
                      <p className="text-[11px] text-slate-400">
                        {ex.test_type} &middot; {ex.duration_minutes} mins &middot; {ex.total_marks} marks
                      </p>
                    </div>
                    <Link
                      href={
                        ex.state === 'View Result' && ex.attempt?.id
                          ? `/tests/${ex.attempt.id}/result`
                          : `/tests/${ex.id}/attempt`
                      }
                      className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold shrink-0"
                    >
                      {ex.state || 'Start'}
                    </Link>
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
      )}

      {/* SECURE DOCUMENT VIEWER MODAL */}
      {viewerItem && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-5xl">
            <SecureDocumentViewer
              itemId={viewerItem.id}
              pagesUrl={viewerItem.viewer_url || undefined}
              onClose={() => setViewerItem(null)}
            />
          </div>
        </div>
      )}

      {/* LECTURE PLAYER MODAL */}
      {playingLecture && (
        <div className="fixed inset-0 z-50 bg-black/85 backdrop-blur-sm flex items-center justify-center p-4">
          <Card className="w-full max-w-4xl bg-slate-900 border-slate-800 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-white">
                Lecture {playingLecture.lecture_number}: {playingLecture.title}
              </h3>
              <button type="button" onClick={() => setPlayingLecture(null)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            {isLoadingPlayback ? (
              <div className="aspect-video flex items-center justify-center bg-black rounded-xl">
                <Loader2 className="w-6 h-6 animate-spin text-brand-400" />
              </div>
            ) : playback?.youtube_video_id ? (
              <div className="aspect-video rounded-xl overflow-hidden bg-black">
                <iframe
                  className="w-full h-full"
                  src={`https://www.youtube-nocookie.com/embed/${playback.youtube_video_id}?rel=0`}
                  allow="autoplay; encrypted-media; picture-in-picture"
                  allowFullScreen
                />
              </div>
            ) : playback?.manifest_url ? (
              <HlsVideoPlayer
                title={playingLecture.title}
                lectureId={playingLecture.id}
                videoId={playback.video_id}
                manifestUrl={playback.manifest_url}
                posterUrl={playback.poster_url}
                vttUrl={playback.vtt_url}
                initialPositionSeconds={playback.last_position_seconds}
              />
            ) : playback?.playback_state === 'failed' || playback?.status === 'FAILED' ? (
              <p className="text-xs text-rose-400 py-8 text-center">
                {playback.error_message || 'Video processing failed. Please contact support.'}
              </p>
            ) : playback?.playback_state === 'streaming_not_configured' ? (
              <p className="text-xs text-amber-300 py-8 text-center">
                Video streaming is not configured yet. Please contact support.
              </p>
            ) : playback?.playback_state === 'processing' ||
              playback?.status === 'QUEUED' ||
              playback?.status === 'UPLOADED' ||
              playback?.status === 'PROCESSING' ? (
              <p className="text-xs text-slate-300 py-8 text-center">
                This video is being processed. Please check back soon.
              </p>
            ) : (
              <p className="text-xs text-slate-400 py-8 text-center">Video is not available yet.</p>
            )}
          </Card>
        </div>
      )}

      {/* INTERACTIVE DPP MODAL (No PDF download) */}
      {activeDpp && (
        <div
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4 select-none"
          onContextMenu={(e) => e.preventDefault()}
        >
          <Card className="relative overflow-hidden w-full max-w-3xl max-h-[90vh] overflow-y-auto bg-slate-900 border-slate-800 p-6 space-y-4">
            <ContentWatermarkOverlay text={dppWatermark} className="fixed inset-0 z-40" />
            <div className="relative z-10 flex items-center justify-between pb-3 border-b border-slate-800">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-base font-bold text-white">{activeDpp.title}</h3>
                  {dppWatermark && (
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300">
                      {dppWatermark}
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-400">Interactive question-by-question practice</p>
              </div>
              <button type="button" onClick={() => setActiveDpp(null)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>

            {isLoadingDpp ? (
              <div className="py-12 flex justify-center">
                <Loader2 className="w-6 h-6 animate-spin text-emerald-400" />
              </div>
            ) : dppQuestions.length === 0 ? (
              <p className="text-xs text-slate-400 py-8 text-center">No questions in this DPP yet.</p>
            ) : (
              <div className="space-y-4">
                {dppResult && (
                  <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200">
                    Score: <strong>{dppResult.score}</strong> / {dppResult.total_marks} · Correct:{' '}
                    {dppResult.correct} · Wrong: {dppResult.wrong}
                  </div>
                )}

                {dppQuestions.map((q, idx) => {
                  const sol = dppResult?.solutions?.[q.id];
                  const qType = q.question_type || 'SINGLE';
                  return (
                    <div key={q.id} className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
                      <div className="text-sm text-white font-medium">
                        <span className="text-brand-400 font-bold mr-1.5">Q{idx + 1}.</span>
                        <span className="text-[10px] font-mono text-slate-400 mr-2">[{qType}]</span>
                        <MathText content={q.questionText || q.question_text || ''} imageUrl={q.question_image_url} />
                      </div>
                      {qType === 'NUMERICAL' ? (
                        <div className="space-y-1.5 max-w-xs">
                          <input
                            type="number"
                            step="any"
                            disabled={!!dppResult}
                            value={typeof dppAnswers[q.id] === 'string' ? (dppAnswers[q.id] as string) : ''}
                            onChange={(e) => setDppAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))}
                            placeholder="Enter integer or decimal answer..."
                            className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs font-mono text-white focus:outline-none focus:border-brand-500"
                          />
                        </div>
                      ) : qType === 'multi_part_numerical' ? (
                        <div className="space-y-1.5 max-w-xs">
                          {(q.multi_part_labels?.length ? q.multi_part_labels : ['part_1', 'part_2']).map((lbl, pIdx) => {
                            let parsed: Record<string, string> = {};
                            try {
                              if (typeof dppAnswers[q.id] === 'string' && dppAnswers[q.id]) {
                                parsed = JSON.parse(dppAnswers[q.id] as string);
                              }
                            } catch {
                              parsed = {};
                            }
                            return (
                              <input
                                key={lbl}
                                type="number"
                                step="any"
                                disabled={!!dppResult}
                                value={parsed[lbl] ?? ''}
                                onChange={(e) => {
                                  const next = { ...parsed, [lbl]: e.target.value };
                                  setDppAnswers((prev) => ({ ...prev, [q.id]: JSON.stringify(next) }));
                                }}
                                placeholder={`Part ${pIdx + 1} (${lbl})...`}
                                className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs font-mono text-white focus:outline-none focus:border-cyan-500"
                              />
                            );
                          })}
                        </div>
                      ) : qType === 'symbolic_numerical' ? (
                        <div className="space-y-1.5 max-w-sm">
                          <input
                            type="text"
                            disabled={!!dppResult}
                            value={typeof dppAnswers[q.id] === 'string' ? (dppAnswers[q.id] as string) : ''}
                            onChange={(e) => setDppAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))}
                            placeholder="Enter LaTeX expression..."
                            className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs font-mono text-white focus:outline-none focus:border-amber-500"
                          />
                        </div>
                      ) : (
                        <div className="space-y-1.5">
                          {q.options.map((opt) => {
                            const curr = dppAnswers[q.id];
                            const selected = Array.isArray(curr) ? curr.includes(opt.id) : curr === opt.id;
                            const isRight = Boolean(sol?.correctOptions?.includes(opt.id) || sol?.correctAnswerId === opt.id);
                            return (
                              <button
                                key={opt.id}
                                type="button"
                                disabled={!!dppResult}
                                onClick={() => {
                                  if (qType === 'MULTIPLE') {
                                    setDppAnswers((prev) => {
                                      const existing = Array.isArray(prev[q.id]) ? (prev[q.id] as string[]) : [];
                                      const next = existing.includes(opt.id)
                                        ? existing.filter((id) => id !== opt.id)
                                        : [...existing, opt.id];
                                      return { ...prev, [q.id]: next };
                                    });
                                  } else {
                                    setDppAnswers((prev) => ({ ...prev, [q.id]: opt.id }));
                                  }
                                }}
                                className={`w-full text-left p-2.5 rounded-lg border text-xs transition-all flex items-center gap-2 ${
                                  isRight
                                    ? 'bg-emerald-500/15 border-emerald-500 text-emerald-200'
                                    : selected
                                      ? 'bg-brand-500/20 border-brand-500 text-white'
                                      : 'bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-700'
                                }`}
                              >
                                <span
                                  className={`w-4 h-4 shrink-0 border flex items-center justify-center text-[10px] ${
                                    qType === 'MULTIPLE' ? 'rounded' : 'rounded-full'
                                  } ${selected ? 'bg-brand-500 border-brand-400 text-white' : 'border-slate-600'}`}
                                >
                                  {selected ? '✓' : ''}
                                </span>
                                <div className="flex-1 min-w-0">
                                  <MathText content={opt.text || opt.option_text || ''} imageUrl={opt.image_url} />
                                </div>
                              </button>
                            );
                          })}
                        </div>
                      )}
                      {sol?.explanation && (
                        <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-300">
                          <span className="font-bold text-emerald-400 block mb-1">Solution:</span>
                          <MathText content={sol.explanation} />
                        </div>
                      )}
                    </div>
                  );
                })}

                {!dppResult && (
                  <div className="flex justify-end pt-2">
                    <Button
                      disabled={isSubmittingDpp}
                      onClick={handleSubmitDpp}
                      className="bg-emerald-600 hover:bg-emerald-500 text-white"
                    >
                      {isSubmittingDpp ? 'Submitting...' : 'Submit DPP'}
                    </Button>
                  </div>
                )}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* ENROLLMENT / PAYMENT MODAL */}
      {isEnrollModalOpen && (
        <EnrollmentModal
          isOpen={isEnrollModalOpen}
          onClose={() => {
            setIsEnrollModalOpen(false);
            loadCourse();
          }}
          courseTitle={course.title}
          courseSubtitle={course.subtitle}
          courseId={course.id}
          price={course.price}
          isFree={isFree}
        />
      )}
    </div>
  );
}
