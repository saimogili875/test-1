'use client';

import React, { useState, useEffect, useMemo } from 'react';
import Link from 'next/link';
import { useEnrollment } from '@/hooks/use-enrollment';
import { useActiveCourse } from '@/hooks/use-active-course';
import { CourseSwitcher } from '@/components/courses/CourseSwitcher';
import { apiClient } from '@/lib/api-client';
import { asList } from '@/lib/api-utils';
import {
  Edit3,
  ChevronRight,
  ArrowLeft,
  Atom,
  FlaskConical,
  Calculator,
  Sparkles,
  Lock,
  Clock,
  Award,
  RotateCcw,
  Loader2,
  BookOpen,
  Bookmark,
  Eraser,
  Check,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { MathText } from '@/components/ui/math-text';
import { ContentWatermarkOverlay } from '@/components/ui/ContentWatermarkOverlay';

interface ApiSubject {
  id: string;
  name: string;
  slug: string;
  description?: string;
  academic_class_id?: string;
  academic_class_name?: string;
  class_id?: string;
  class_name?: string;
}

interface ApiChapter {
  id: string;
  name: string;
  slug: string;
  description?: string;
  order: number;
}

interface ApiDPP {
  id: string;
  title: string;
  dpp_number: number;
  duration_minutes: number;
  question_count?: number;
}

interface ApiQuestionOption {
  id: string;
  text: string;
  image_url?: string;
  is_correct?: boolean;
}

interface ApiQuestion {
  id: string;
  questionText: string;
  question_type?: 'SINGLE' | 'MULTIPLE' | 'NUMERICAL' | 'multi_part_numerical' | 'symbolic_numerical';
  question_image_url?: string;
  ideal_time_seconds?: number;
  options: ApiQuestionOption[];
  multi_part_labels?: string[];
  correctAnswerId?: string;
  explanation?: string;
  solution_image_url?: string;
  correctNumericalLower?: string | null;
  correctNumericalUpper?: string | null;
  correctMultiPartAnswers?: Record<string, number | string> | Array<number | string> | null;
  correctSymbolicAnswer?: string | null;
  positive_marks: number;
  negative_marks: number;
}

interface ApiDPPDetail {
  id: string;
  title: string;
  duration_minutes: number;
  watermark_text?: string;
  questions: ApiQuestion[];
  in_progress_attempt?: {
    attempt_id: string;
    answers: Record<string, string>;
    marked_for_review: string[];
    time_spent_by_question: Record<string, number>;
    remaining_seconds: number;
  } | null;
}

interface SubmitResult {
  score: number;
  total: number;
  correct: number;
  incorrect: number;
  unattempted: number;
  accuracy: number;
  timed_out?: boolean;
  per_question?: Array<{ question_id: string; status: string; time_spent_seconds: number }>;
  solutions?: Record<string, {
    question_type?: string;
    correctAnswerId: string;
    correctOptions: string[];
    correctNumericalLower?: string | null;
    correctNumericalUpper?: string | null;
    correctMultiPartAnswers?: Record<string, number | string> | Array<number | string> | null;
    correctSymbolicAnswer?: string | null;
    explanation: string;
    solution_image_url?: string;
  }>;
}

export default function PracticePage() {
  const { isEnrolled } = useEnrollment();
  const {
    enrolledCourses,
    allCourses,
    activeCourse,
    setActiveCourse,
    isEnrolledInAny,
    enrolledCount,
  } = useActiveCourse();

  const enrolled = isEnrolledInAny || isEnrolled();

  // Navigation step states
  const [selectedCourse, setSelectedCourse] = useState<boolean>(false);

  // Auto-enter course if enrolled in 1+ courses
  useEffect(() => {
    if (activeCourse && enrolledCount > 0) {
      setSelectedCourse(true);
    }
  }, [activeCourse, enrolledCount]);
  const [selectedSubject, setSelectedSubject] = useState<ApiSubject | null>(null);
  const [selectedChapter, setSelectedChapter] = useState<ApiChapter | null>(null);
  const [activeDPP, setActiveDPP] = useState<ApiDPPDetail | null>(null);

  // Data states
  const [subjects, setSubjects] = useState<ApiSubject[]>([]);
  const [chapters, setChapters] = useState<ApiChapter[]>([]);
  const [dpps, setDpps] = useState<ApiDPP[]>([]);

  // Loading states
  const [isLoadingSubjects, setIsLoadingSubjects] = useState(false);
  const [isLoadingChapters, setIsLoadingChapters] = useState(false);
  const [isLoadingDpps, setIsLoadingDpps] = useState(false);
  const [isLoadingQuestions, setIsLoadingQuestions] = useState(false);

  // Active DPP Quiz Execution States
  const [currentQuestionIdx, setCurrentQuestionIdx] = useState(0);
  const [userAnswers, setUserAnswers] = useState<Record<string, string>>({});
  const [markedForReview, setMarkedForReview] = useState<string[]>([]);
  const [timeSpentByQ, setTimeSpentByQ] = useState<Record<string, number>>({});
  const [timeRemaining, setTimeRemaining] = useState<number | null>(null);
  const [autosaveStatus, setAutosaveStatus] = useState<'idle' | 'saving' | 'saved'>('idle');
  const [isSubmittingQuiz, setIsSubmittingQuiz] = useState(false);
  const [isSubmitted, setIsSubmitted] = useState(false);
  const [submitResult, setSubmitResult] = useState<SubmitResult | null>(null);

  // 1. Fetch Subjects for active course directly
  useEffect(() => {
    let isMounted = true;
    if (!activeCourse?.id) {
      setSubjects([]);
      setIsLoadingSubjects(false);
      return;
    }

    setIsLoadingSubjects(true);
    apiClient.get<ApiSubject[] | { results?: ApiSubject[] }>(`/academics/subjects/?course=${activeCourse.id}`)
      .then((data) => {
        if (!isMounted) return;
        const list = asList<ApiSubject>(data);
        setSubjects(list);
      })
      .catch((err) => {
        console.warn('Failed to load course subjects for practice:', err);
        if (isMounted) setSubjects([]);
      })
      .finally(() => {
        if (isMounted) setIsLoadingSubjects(false);
      });

    return () => {
      isMounted = false;
    };
  }, [activeCourse?.id]);

  // Group subjects by academic class
  const groupedSubjects = useMemo(() => {
    const map = new Map<string, { classId: string; className: string; subjects: ApiSubject[] }>();
    subjects.forEach((subj) => {
      const classId = subj.academic_class_id || subj.class_id || 'unassigned';
      const className = subj.academic_class_name || subj.class_name || 'Course Syllabus';
      if (!map.has(classId)) {
        map.set(classId, { classId, className, subjects: [] });
      }
      map.get(classId)!.subjects.push(subj);
    });
    return Array.from(map.values());
  }, [subjects]);

  // 2. Fetch Chapters when subject selected
  useEffect(() => {
    if (!selectedSubject) {
      setChapters([]);
      return;
    }

    let isMounted = true;
    setIsLoadingChapters(true);
    const courseQuery = activeCourse?.id ? `?course=${activeCourse.id}` : '';
    apiClient.get<ApiChapter[]>(`/academics/subjects/${selectedSubject.id}/chapters/${courseQuery}`)
      .then((data) => {
        if (!isMounted) return;
        setChapters(asList<ApiChapter>(data));
      })
      .catch((err) => {
        console.warn('Failed to load chapters:', err);
        if (isMounted) setChapters([]);
      })
      .finally(() => {
        if (isMounted) setIsLoadingChapters(false);
      });

    return () => {
      isMounted = false;
    };
  }, [selectedSubject, activeCourse?.id]);

  // 3. Fetch DPPs when chapter selected
  useEffect(() => {
    if (!selectedChapter) {
      setDpps([]);
      return;
    }

    let isMounted = true;
    setIsLoadingDpps(true);
    const courseQuery = activeCourse?.id ? `&course=${activeCourse.id}` : '';
    apiClient.get<ApiDPP[]>(`/questions/dpps/?chapter=${selectedChapter.id}${courseQuery}`)
      .then((data) => {
        if (!isMounted) return;
        setDpps(asList<ApiDPP>(data));
      })
      .catch((err) => {
        console.warn('Failed to load DPPs:', err);
        if (isMounted) setDpps([]);
      })
      .finally(() => {
        if (isMounted) setIsLoadingDpps(false);
      });

    return () => {
      isMounted = false;
    };
  }, [selectedChapter, activeCourse?.id]);

  // 4. Select and Load DPP questions (starts/resumes server-side IN_PROGRESS attempt)
  const handleSelectDPP = (dppItem: ApiDPP) => {
    setIsLoadingQuestions(true);
    apiClient.get<ApiDPPDetail>(`/questions/dpps/${dppItem.id}/questions/?start=1`)
      .then((detail) => {
        setActiveDPP(detail);
        setCurrentQuestionIdx(0);
        const draft = detail.in_progress_attempt;
        setUserAnswers(draft?.answers || {});
        setMarkedForReview(draft?.marked_for_review || []);
        setTimeSpentByQ(draft?.time_spent_by_question || {});
        setTimeRemaining(draft ? draft.remaining_seconds : (detail.duration_minutes || 20) * 60);
        setAutosaveStatus('idle');
        setIsSubmitted(false);
        setSubmitResult(null);
      })
      .catch((err) => {
        console.warn('Failed to load DPP questions:', err);
      })
      .finally(() => {
        setIsLoadingQuestions(false);
      });
  };

  const persistAutosave = async (
    nextAnswers: Record<string, string>,
    nextMarked: string[],
    nextTimeSpent: Record<string, number>
  ) => {
    if (!activeDPP || isSubmitted) return;
    setAutosaveStatus('saving');
    try {
      await apiClient.post(`/questions/dpps/${activeDPP.id}/autosave/`, {
        answers: nextAnswers,
        marked_for_review: nextMarked,
        time_spent_by_question: nextTimeSpent,
      });
      setAutosaveStatus('saved');
    } catch {
      setAutosaveStatus('idle');
    }
  };

  const handleSelectOption = (questionId: string, optionId: string, qType?: string) => {
    if (isSubmitted) return;
    setUserAnswers((prev) => {
      let nextVal = optionId;
      if (qType === 'MULTIPLE') {
        const cur = (prev[questionId] || '').split(',').filter(Boolean);
        nextVal = cur.includes(optionId)
          ? cur.filter((id) => id !== optionId).join(',')
          : [...cur, optionId].join(',');
      }
      const next = { ...prev, [questionId]: nextVal };
      return next;
    });
  };

  const handleClearResponse = (questionId: string) => {
    if (isSubmitted) return;
    const next = { ...userAnswers };
    delete next[questionId];
    setUserAnswers(next);
    persistAutosave(next, markedForReview, timeSpentByQ);
  };

  const handleToggleMarkReview = (questionId: string) => {
    if (isSubmitted) return;
    const next = markedForReview.includes(questionId)
      ? markedForReview.filter((id) => id !== questionId)
      : [...markedForReview, questionId];
    setMarkedForReview(next);
    persistAutosave(userAnswers, next, timeSpentByQ);
  };

  const handleSubmitQuiz = async () => {
    if (!activeDPP || isSubmittingQuiz) return;
    setIsSubmittingQuiz(true);

    try {
      const res = await apiClient.post<SubmitResult>(`/questions/dpps/${activeDPP.id}/submit/`, {
        answers: userAnswers,
        marked_for_review: markedForReview,
        time_spent_by_question: timeSpentByQ,
      });
      setSubmitResult(res);
      if (res.solutions) {
        setActiveDPP((prev) => {
          if (!prev) return null;
          return {
            ...prev,
            questions: prev.questions.map((q) => {
              const sol = res.solutions?.[q.id];
              if (!sol) return q;
              return {
                ...q,
                correctAnswerId: sol.correctAnswerId,
                explanation: sol.explanation,
                solution_image_url: sol.solution_image_url,
                correctNumericalLower: sol.correctNumericalLower,
                correctNumericalUpper: sol.correctNumericalUpper,
                correctMultiPartAnswers: sol.correctMultiPartAnswers,
                correctSymbolicAnswer: sol.correctSymbolicAnswer,
                options: q.options.map((opt) => ({
                  ...opt,
                  is_correct: sol.correctOptions?.includes(opt.id) || opt.id === sol.correctAnswerId,
                })),
              };
            }),
          };
        });
      }
      setIsSubmitted(true);
    } catch {
      setIsSubmitted(true);
    } finally {
      setIsSubmittingQuiz(false);
    }
  };

  // Countdown timer + per-question time tracker (auto-submits on 0)
  useEffect(() => {
    if (!activeDPP || isSubmitted || timeRemaining === null) return;
    if (timeRemaining <= 0) {
      handleSubmitQuiz();
      return;
    }
    const timer = setInterval(() => {
      setTimeRemaining((prev) => (prev !== null && prev > 0 ? prev - 1 : 0));
      const q = activeDPP.questions[currentQuestionIdx];
      if (q) {
        setTimeSpentByQ((prev) => ({ ...prev, [q.id]: (prev[q.id] || 0) + 1 }));
      }
    }, 1000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeDPP, isSubmitted, timeRemaining, currentQuestionIdx]);

  const getSubjectIcon = (name: string) => {
    const lower = name.toLowerCase();
    if (lower.includes('phys')) return Atom;
    if (lower.includes('chem')) return FlaskConical;
    return Calculator;
  };

  const currentQ = activeDPP && activeDPP.questions ? activeDPP.questions[currentQuestionIdx] : null;

  return (
    <div className="space-y-6 pb-12">
      {/* Top Breadcrumb & Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-800/80 pb-4">
        <div>
          <div className="flex items-center gap-2 text-xs text-slate-400 mb-1 font-medium">
            <Link href="/" className="hover:text-blue-400 transition-colors">
              Home
            </Link>
            <ChevronRight className="w-3 h-3 text-slate-600" />
            <span className="text-slate-200 font-semibold">Practice</span>
            {selectedSubject && (
              <>
                <ChevronRight className="w-3 h-3 text-slate-600" />
                <span>{selectedSubject.name}</span>
              </>
            )}
            {selectedChapter && (
              <>
                <ChevronRight className="w-3 h-3 text-slate-600" />
                <span className="truncate max-w-[140px]">{selectedChapter.name}</span>
              </>
            )}
            {activeDPP && (
              <>
                <ChevronRight className="w-3 h-3 text-slate-600" />
                <span className="truncate max-w-[140px]">{activeDPP.title}</span>
              </>
            )}
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-100 flex items-center gap-2">
            <span>Daily Practice Problems (DPP)</span>
            <Sparkles className="w-4 h-4 text-emerald-400" />
          </h1>
        </div>

        {selectedCourse && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              if (activeDPP) setActiveDPP(null);
              else if (selectedChapter) setSelectedChapter(null);
              else if (selectedSubject) setSelectedSubject(null);
              else setSelectedCourse(false);
            }}
            className="gap-1.5 text-xs border-slate-800 text-slate-300 hover:bg-slate-900"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back</span>
          </Button>
        )}
      </div>

      {/* Course Switcher */}
      <CourseSwitcher
        activeCourse={activeCourse}
        courses={enrolledCount > 0 ? enrolledCourses : allCourses}
        onSelectCourse={(c) => {
          setActiveCourse(c);
          setSelectedCourse(true);
          setSelectedSubject(null);
          setSelectedChapter(null);
          setActiveDPP(null);
        }}
        isEnrolledInAny={isEnrolledInAny}
        enrolledCount={enrolledCount}
      />

      {/* VIEW 1: NOT ENROLLED */}
      {!enrolled ? (
        <div className="space-y-6">
          <Card className="p-8 text-center space-y-4 max-w-2xl mx-auto border-purple-900/40 bg-slate-900/90 shadow-2xl">
            <div className="w-14 h-14 rounded-2xl bg-amber-500/10 border border-amber-500/20 text-amber-400 flex items-center justify-center mx-auto shadow-inner">
              <Lock className="w-7 h-7" />
            </div>
            <div className="space-y-2">
              <Badge variant="blue">Practice Catalog</Badge>
              <h2 className="text-2xl font-extrabold text-white">Select a Course to Unlock Practice Sets</h2>
              <p className="text-xs sm:text-sm text-slate-300 max-w-md mx-auto leading-relaxed">
                You are previewing courses. Enroll in a course to unlock DPPs, CBT chapter practice sets, and solutions.
              </p>
            </div>
          </Card>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 max-w-4xl mx-auto">
            {allCourses.map((c) => (
              <Card key={c.id} className="p-5 space-y-4 bg-slate-900/90 border-slate-800 flex flex-col justify-between">
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <Badge variant="blue">{c.exam_type || 'JEE'}</Badge>
                    <span className="font-bold text-amber-400 text-sm">
                      {c.is_free ? 'Free' : `₹${c.price}`}
                    </span>
                  </div>
                  <h3 className="font-extrabold text-lg text-slate-100">{c.title}</h3>
                  <p className="text-xs text-slate-400 line-clamp-2">{c.description || 'Structured JEE practice drills and tests'}</p>
                </div>
                <div className="flex items-center justify-between pt-3 border-t border-slate-800 gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setActiveCourse(c);
                      setSelectedCourse(true);
                    }}
                    className="text-xs border-slate-700 text-slate-300 hover:text-white"
                  >
                    View Previews
                  </Button>
                  <Link href={`/courses`}>
                    <Button size="sm" className="bg-amber-600 hover:bg-amber-500 text-slate-950 font-bold text-xs">
                      Enroll / Buy
                    </Button>
                  </Link>
                </div>
              </Card>
            ))}
          </div>
        </div>
      ) : isLoadingQuestions ? (
        <div className="flex items-center justify-center min-h-[300px]">
          <Loader2 className="w-8 h-8 text-emerald-500 animate-spin" />
        </div>
      ) : activeDPP && activeDPP.questions && activeDPP.questions.length > 0 && currentQ ? (
        /* VIEW 6: ACTIVE DPP QUIZ INTERFACE */
        <div
          className="relative space-y-6 max-w-4xl mx-auto select-none"
          onContextMenu={(e) => e.preventDefault()}
        >
          <ContentWatermarkOverlay text={activeDPP.watermark_text} className="fixed inset-0 z-30" />
          {/* Header Bar */}
          <div className="relative z-10 flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-xl bg-slate-900 border border-slate-800">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="purple">DPP Quiz</Badge>
                <h3 className="font-extrabold text-base text-white">{activeDPP.title}</h3>
                {activeDPP.watermark_text && (
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300">
                    {activeDPP.watermark_text}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                Question {currentQuestionIdx + 1} of {activeDPP.questions.length} • Marking (+{currentQ.positive_marks} / -{currentQ.negative_marks})
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {autosaveStatus === 'saving' && (
                <span className="text-[11px] text-slate-400">Saving...</span>
              )}
              {autosaveStatus === 'saved' && (
                <span className="text-[11px] text-emerald-400 flex items-center gap-1">
                  <Check className="w-3 h-3" /> Saved
                </span>
              )}
              <span
                className={`text-xs flex items-center gap-1 font-mono px-2.5 py-1 rounded-lg border ${
                  timeRemaining !== null && timeRemaining < 120 && !isSubmitted
                    ? 'text-rose-300 bg-rose-950/60 border-rose-800 animate-pulse'
                    : 'text-slate-200 bg-slate-950 border-slate-800'
                }`}
              >
                <Clock className="w-3.5 h-3.5" />
                {timeRemaining !== null
                  ? `${String(Math.floor(timeRemaining / 60)).padStart(2, '0')}:${String(timeRemaining % 60).padStart(2, '0')}`
                  : `${activeDPP.duration_minutes || 30}:00`}
              </span>
              {!isSubmitted ? (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={handleSubmitQuiz}
                  isLoading={isSubmittingQuiz}
                  className="font-bold text-xs"
                >
                  Submit DPP
                </Button>
              ) : (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setUserAnswers({});
                    setIsSubmitted(false);
                    setSubmitResult(null);
                    setCurrentQuestionIdx(0);
                  }}
                  className="gap-1.5 text-xs text-emerald-400 border-emerald-900"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Re-attempt</span>
                </Button>
              )}
            </div>
          </div>

          {/* Submission Result Score Card */}
          {isSubmitted && submitResult && (
            <Card className="p-6 bg-slate-900 border-slate-800 space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Award className="w-5 h-5 text-emerald-400" />
                  <h4 className="font-bold text-base text-white">DPP Attempt Summary</h4>
                </div>
                <Badge variant="emerald">{submitResult.accuracy}% Accuracy</Badge>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center text-xs">
                <div className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                  <div className="text-slate-400">Score</div>
                  <div className="text-lg font-black text-emerald-400">{submitResult.score}</div>
                </div>
                <div className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                  <div className="text-slate-400">Correct</div>
                  <div className="text-lg font-black text-blue-400">{submitResult.correct}</div>
                </div>
                <div className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                  <div className="text-slate-400">Incorrect</div>
                  <div className="text-lg font-black text-rose-400">{submitResult.incorrect}</div>
                </div>
                <div className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                  <div className="text-slate-400">Unattempted</div>
                  <div className="text-lg font-black text-slate-400">{submitResult.unattempted}</div>
                </div>
              </div>
            </Card>
          )}

          {/* Question Display Card + Palette */}
          <Card className="p-6 sm:p-8 space-y-6 bg-slate-900 border-slate-800">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono font-bold text-blue-400 bg-blue-950/80 px-2.5 py-1 rounded-md border border-blue-900">
                    Question {currentQuestionIdx + 1} of {activeDPP.questions.length}
                  </span>
                  <Badge variant="outline" className="text-[10px] border-slate-700 text-slate-300">
                    {currentQ.question_type === 'NUMERICAL'
                      ? 'Numerical'
                      : currentQ.question_type === 'multi_part_numerical'
                      ? 'Multi-Part Numerical'
                      : currentQ.question_type === 'symbolic_numerical'
                      ? 'Symbolic Numerical'
                      : currentQ.question_type === 'MULTIPLE'
                      ? 'Multiple Correct'
                      : 'Single Choice'}
                  </Badge>
                </div>
                <span className="text-[11px] font-mono text-slate-400">
                  +{currentQ.positive_marks} / -{currentQ.negative_marks} marks
                </span>
              </div>
              <div className="text-base sm:text-lg text-slate-100 font-medium leading-relaxed">
                <MathText content={currentQ.questionText} imageUrl={currentQ.question_image_url} />
              </div>
            </div>

            {/* Dynamic Answer Input: Numerical Keypad OR 4 Options */}
            {currentQ.question_type === 'NUMERICAL' ? (
              <div className="space-y-3 max-w-sm">
                <label className="block text-xs font-semibold text-slate-400 uppercase tracking-wider">
                  Enter Numerical Answer
                </label>
                <input
                  type="text"
                  inputMode="decimal"
                  disabled={isSubmitted}
                  value={userAnswers[currentQ.id] || ''}
                  onChange={(e) => {
                    const val = e.target.value.replace(/[^0-9.-]/g, '');
                    setUserAnswers((prev) => ({ ...prev, [currentQ.id]: val }));
                  }}
                  placeholder="e.g. 42 or 3.14"
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-4 py-3 text-base font-mono text-white focus:outline-none focus:border-blue-500"
                />
                {!isSubmitted && (
                  <div className="grid grid-cols-4 gap-2 pt-1">
                    {['7', '8', '9', '⌫', '4', '5', '6', '-', '1', '2', '3', '.', '0', 'C'].map((key) => (
                      <button
                        key={key}
                        type="button"
                        onClick={() => {
                          const cur = userAnswers[currentQ.id] || '';
                          let next = cur;
                          if (key === '⌫') next = cur.slice(0, -1);
                          else if (key === 'C') next = '';
                          else if (key === '-' && cur.length === 0) next = '-';
                          else if (key === '.' && !cur.includes('.')) next = cur + '.';
                          else if (/^[0-9]$/.test(key)) next = cur + key;
                          setUserAnswers((prev) => ({ ...prev, [currentQ.id]: next }));
                        }}
                        className="py-2.5 rounded-lg bg-slate-950 border border-slate-800 hover:bg-slate-800 text-sm font-mono font-bold text-slate-200"
                      >
                        {key}
                      </button>
                    ))}
                  </div>
                )}
                {isSubmitted && currentQ.correctNumericalLower !== undefined && (
                  <div className="p-3 rounded-xl bg-emerald-950/40 border border-emerald-700/50 text-xs text-emerald-300 font-mono">
                    Correct Answer:{' '}
                    {currentQ.correctNumericalUpper && currentQ.correctNumericalUpper !== currentQ.correctNumericalLower
                      ? `${currentQ.correctNumericalLower} to ${currentQ.correctNumericalUpper}`
                      : currentQ.correctNumericalLower}
                  </div>
                )}
              </div>
            ) : currentQ.question_type === 'multi_part_numerical' ? (
              <div className="space-y-3 max-w-md">
                <label className="block text-xs font-semibold text-slate-400 uppercase tracking-wider">
                  Enter Multi-Part Numerical Answers
                </label>
                {(() => {
                  const labels = currentQ.multi_part_labels?.length ? currentQ.multi_part_labels : ['part_1', 'part_2'];
                  let parsed: Record<string, string> = {};
                  try {
                    const raw = userAnswers[currentQ.id];
                    if (raw) parsed = JSON.parse(raw);
                  } catch {
                    parsed = {};
                  }
                  return labels.map((lbl, idx) => (
                    <div key={lbl} className="space-y-1">
                      <span className="text-[11px] font-mono text-slate-400">
                        Part {idx + 1} ({lbl.replace(/_/g, ' ')})
                      </span>
                      <input
                        type="number"
                        step="any"
                        disabled={isSubmitted}
                        value={parsed[lbl] ?? ''}
                        onChange={(e) => {
                          const next = { ...parsed, [lbl]: e.target.value };
                          setUserAnswers((prev) => ({ ...prev, [currentQ.id]: JSON.stringify(next) }));
                        }}
                        placeholder={`Enter value for ${lbl}...`}
                        className="w-full bg-slate-950 border border-slate-700 rounded-xl px-4 py-2.5 text-sm font-mono text-white focus:outline-none focus:border-cyan-500"
                      />
                    </div>
                  ));
                })()}
                {isSubmitted && currentQ.correctMultiPartAnswers && (
                  <div className="p-3 rounded-xl bg-emerald-950/40 border border-emerald-700/50 text-xs text-emerald-300 font-mono space-y-1">
                    <div className="font-bold">Correct Answers:</div>
                    {Object.entries(currentQ.correctMultiPartAnswers).map(([k, v]) => (
                      <div key={k}>{k.replace(/_/g, ' ')}: {String(v)}</div>
                    ))}
                  </div>
                )}
              </div>
            ) : currentQ.question_type === 'symbolic_numerical' ? (
              <div className="space-y-3 max-w-md">
                <label className="block text-xs font-semibold text-slate-400 uppercase tracking-wider">
                  Enter Symbolic Expression (LaTeX)
                </label>
                <input
                  type="text"
                  disabled={isSubmitted}
                  value={userAnswers[currentQ.id] || ''}
                  onChange={(e) => setUserAnswers((prev) => ({ ...prev, [currentQ.id]: e.target.value }))}
                  placeholder="e.g. \frac{52!}{(13!)^4\times4!}"
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-4 py-3 text-sm font-mono text-white focus:outline-none focus:border-amber-500"
                />
                {userAnswers[currentQ.id] && (
                  <div className="p-2.5 rounded-xl bg-slate-950/70 border border-slate-800 text-xs text-slate-200">
                    Preview: <MathText content={`$${userAnswers[currentQ.id]}$`} />
                  </div>
                )}
                {isSubmitted && currentQ.correctSymbolicAnswer && (
                  <div className="p-3 rounded-xl bg-emerald-950/40 border border-emerald-700/50 text-xs text-emerald-300">
                    Correct Answer: <MathText content={`$${currentQ.correctSymbolicAnswer}$`} />
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-3">
                {currentQ.options.map((opt, oIdx) => {
                  const optLetter = String.fromCharCode(65 + oIdx);
                  const rawSelected = userAnswers[currentQ.id] || '';
                  const isSelected =
                    currentQ.question_type === 'MULTIPLE'
                      ? rawSelected.split(',').includes(opt.id)
                      : rawSelected === opt.id || rawSelected === optLetter;
                  const isCorrect = isSubmitted && (opt.is_correct || opt.id === currentQ.correctAnswerId);
                  const isWrongSelection = isSubmitted && isSelected && !isCorrect;

                  return (
                    <button
                      key={opt.id}
                      type="button"
                      disabled={isSubmitted}
                      onClick={() => handleSelectOption(currentQ.id, opt.id, currentQ.question_type)}
                      className={`w-full text-left p-4 rounded-xl border transition-all duration-150 flex items-start gap-3.5 ${
                        isCorrect
                          ? 'border-emerald-500 bg-emerald-950/40 text-emerald-200 font-semibold'
                          : isWrongSelection
                          ? 'border-rose-500 bg-rose-950/40 text-rose-200'
                          : isSelected
                          ? 'border-blue-500 bg-blue-950/30 text-white'
                          : 'border-slate-800 bg-slate-950/50 hover:bg-slate-800/60 text-slate-300'
                      }`}
                    >
                      <span
                        className={`w-7 h-7 rounded-lg flex items-center justify-center font-bold text-xs shrink-0 ${
                          isCorrect
                            ? 'bg-emerald-500 text-slate-950'
                            : isWrongSelection
                            ? 'bg-rose-500 text-white'
                            : isSelected
                            ? 'bg-blue-600 text-white'
                            : 'bg-slate-800 text-slate-400'
                        }`}
                      >
                        {optLetter}
                      </span>
                      <div className="text-sm pt-0.5 flex-1">
                        <MathText content={opt.text} imageUrl={opt.image_url} inline />
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            {/* Explanation on Submission */}
            {isSubmitted && currentQ.explanation && (
              <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5 text-xs">
                <span className="font-bold text-emerald-400 uppercase tracking-wider block">Solution Breakdown</span>
                <div className="text-slate-300 leading-relaxed">
                  <MathText content={currentQ.explanation} imageUrl={currentQ.solution_image_url} />
                </div>
              </div>
            )}

            {/* Action & Navigation Controls */}
            <div className="flex flex-wrap items-center justify-between gap-2 pt-4 border-t border-slate-800">
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setCurrentQuestionIdx((p) => Math.max(0, p - 1))}
                  disabled={currentQuestionIdx === 0}
                  className="text-xs border-slate-800 text-slate-300"
                >
                  ← Previous
                </Button>
                {!isSubmitted && (
                  <>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => handleClearResponse(currentQ.id)}
                      className="gap-1 text-xs border-slate-800 text-slate-300"
                    >
                      <Eraser className="w-3.5 h-3.5" />
                      <span>Clear</span>
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => handleToggleMarkReview(currentQ.id)}
                      className={`gap-1 text-xs ${
                        markedForReview.includes(currentQ.id)
                          ? 'border-amber-500/60 bg-amber-950/40 text-amber-300'
                          : 'border-slate-800 text-slate-300'
                      }`}
                    >
                      <Bookmark className="w-3.5 h-3.5" />
                      <span>{markedForReview.includes(currentQ.id) ? 'Marked' : 'Review'}</span>
                    </Button>
                  </>
                )}
              </div>

              <div className="flex items-center gap-1.5 flex-wrap">
                {activeDPP.questions.map((qItem, idx) => {
                  const isCurrent = idx === currentQuestionIdx;
                  const isMarked = markedForReview.includes(qItem.id);
                  const isAnswered = Boolean(userAnswers[qItem.id]);
                  return (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => setCurrentQuestionIdx(idx)}
                      className={`w-7 h-7 rounded-lg text-xs font-bold transition-all ${
                        isCurrent
                          ? 'bg-blue-600 text-white shadow-md shadow-blue-600/30'
                          : isMarked
                          ? 'bg-amber-500/20 text-amber-300 border border-amber-500/50'
                          : isAnswered
                          ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                          : 'bg-slate-900 text-slate-500 border border-slate-800 hover:bg-slate-800'
                      }`}
                    >
                      {idx + 1}
                    </button>
                  );
                })}
              </div>

              {!isSubmitted ? (
                <Button
                  size="sm"
                  onClick={() => {
                    persistAutosave(userAnswers, markedForReview, timeSpentByQ);
                    if (currentQuestionIdx < activeDPP.questions.length - 1) {
                      setCurrentQuestionIdx((p) => p + 1);
                    }
                  }}
                  className="text-xs bg-blue-600 hover:bg-blue-500 text-white"
                >
                  {currentQuestionIdx === activeDPP.questions.length - 1 ? 'Save' : 'Save & Next →'}
                </Button>
              ) : (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setCurrentQuestionIdx((p) => Math.min(activeDPP.questions.length - 1, p + 1))}
                  disabled={currentQuestionIdx === activeDPP.questions.length - 1}
                  className="text-xs border-slate-800 text-slate-300"
                >
                  Next →
                </Button>
              )}
            </div>
          </Card>
        </div>
      ) : activeDPP && (!activeDPP.questions || activeDPP.questions.length === 0) ? (
        <Card className="p-8 text-center space-y-3 bg-slate-900 border-slate-800 max-w-xl mx-auto">
          <BookOpen className="w-10 h-10 text-slate-500 mx-auto" />
          <h3 className="text-base font-bold text-slate-200">No Questions Added to this DPP Yet</h3>
          <p className="text-xs text-slate-400">Questions linked to this set in the Admin Panel will appear here.</p>
          <Button variant="outline" size="sm" onClick={() => setActiveDPP(null)} className="mt-2">
            Back to DPP Sets
          </Button>
        </Card>
      ) : selectedChapter ? (
        /* VIEW 5: DPPS LIST IN CHAPTER */
        <div className="space-y-6">
          <div className="flex items-center justify-between">
            <div>
              <Badge variant="blue">{selectedSubject?.name}</Badge>
              <h2 className="text-xl font-extrabold text-white mt-1">
                {selectedChapter.name} Practice Sets
              </h2>
              <p className="text-xs text-slate-400">Select a DPP set to begin timed solving</p>
            </div>
          </div>

          {isLoadingDpps ? (
            <div className="flex items-center justify-center min-h-[200px]">
              <Loader2 className="w-8 h-8 text-blue-500 animate-spin" />
            </div>
          ) : dpps.length === 0 ? (
            <Card className="p-8 text-center space-y-2 bg-slate-900 border-slate-800">
              <BookOpen className="w-8 h-8 text-slate-500 mx-auto" />
              <h3 className="text-sm font-bold text-slate-200">No practice sets (DPPs) added yet</h3>
              <p className="text-xs text-slate-400">DPPs for this chapter will appear here once added in the Admin Panel.</p>
            </Card>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {dpps.map((dpp) => (
                <Card
                  key={dpp.id}
                  hoverEffect
                  onClick={() => handleSelectDPP(dpp)}
                  className="cursor-pointer space-y-3 bg-slate-900 border-slate-800 hover:border-emerald-500/50"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="w-10 h-10 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 flex items-center justify-center shrink-0">
                      <Edit3 className="w-5 h-5" />
                    </div>
                    <span className="text-xs text-slate-400 font-mono flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5" /> {dpp.duration_minutes || 30} Mins
                    </span>
                  </div>

                  <div>
                    <h4 className="font-bold text-base text-slate-100">{dpp.title}</h4>
                    <p className="text-xs text-slate-400 mt-0.5">
                      {dpp.question_count ? `${dpp.question_count} Questions` : 'Timed JEE Practice Set'}
                    </p>
                  </div>

                  <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between text-xs font-semibold text-emerald-400">
                    <span>Start Practice Test</span>
                    <ChevronRight className="w-4 h-4" />
                  </div>
                </Card>
              ))}
            </div>
          )}
        </div>
      ) : selectedSubject ? (
        /* VIEW 4: CHAPTERS LIST IN SUBJECT */
        <div className="space-y-6">
          <div>
            {selectedSubject.academic_class_name && (
              <Badge variant="blue" className="capitalize">{selectedSubject.academic_class_name}</Badge>
            )}
            <h2 className="text-xl font-extrabold text-white mt-1">{selectedSubject.name} Chapters</h2>
            <p className="text-xs text-slate-400">Select a chapter to access Daily Practice Problems</p>
          </div>

          {isLoadingChapters ? (
            <div className="flex items-center justify-center min-h-[200px]">
              <Loader2 className="w-8 h-8 text-blue-500 animate-spin" />
            </div>
          ) : chapters.length === 0 ? (
            <Card className="p-8 text-center space-y-2 bg-slate-900 border-slate-800">
              <BookOpen className="w-8 h-8 text-slate-500 mx-auto" />
              <h3 className="text-sm font-bold text-slate-200">No chapters added yet</h3>
              <p className="text-xs text-slate-400">Chapters for {selectedSubject.name} will appear here once added in the Admin Panel.</p>
            </Card>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {chapters.map((chap, idx) => (
                <Card
                  key={chap.id}
                  hoverEffect
                  onClick={() => setSelectedChapter(chap)}
                  className="cursor-pointer space-y-3 bg-slate-900 border-slate-800 hover:border-emerald-500/50"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-extrabold text-emerald-400 bg-emerald-950 px-2.5 py-1 rounded-lg border border-emerald-900">
                      Chapter {idx + 1}
                    </span>
                  </div>

                  <div>
                    <h4 className="font-bold text-base text-slate-100">{chap.name}</h4>
                    <p className="text-xs text-slate-400 mt-1 line-clamp-2">{chap.description || 'Targeted problem sets'}</p>
                  </div>

                  <div className="pt-3 border-t border-slate-800/80 flex items-center justify-between text-xs font-bold text-emerald-400">
                    <span>View DPPs</span>
                    <ChevronRight className="w-4 h-4" />
                  </div>
                </Card>
              ))}
            </div>
          )}
        </div>
      ) : (
        /* VIEW 3: SELECT SUBJECT GROUPED BY CLASS */
        <div className="space-y-8">
          <div>
            <h2 className="text-xl font-extrabold text-white">Daily Practice Problems by Subject</h2>
            <p className="text-xs text-slate-400">Select a subject to practice chapter DPP sets and daily questions</p>
          </div>

          {isLoadingSubjects ? (
            <div className="flex items-center justify-center min-h-[200px]">
              <Loader2 className="w-8 h-8 text-emerald-500 animate-spin" />
            </div>
          ) : groupedSubjects.length === 0 ? (
            <Card className="p-8 text-center space-y-3 bg-slate-900 border-slate-800 max-w-md mx-auto">
              <BookOpen className="w-8 h-8 text-slate-500 mx-auto" />
              <h3 className="text-sm font-bold text-slate-200">No subjects assigned</h3>
              <p className="text-xs text-slate-400">No subjects found for this course syllabus yet.</p>
              <Link href="/courses">
                <Button size="sm" className="bg-emerald-600 hover:bg-emerald-500 text-white text-xs">
                  Explore Courses
                </Button>
              </Link>
            </Card>
          ) : (
            <div className="space-y-8">
              {groupedSubjects.map((group) => (
                <div key={group.classId} className="space-y-4">
                  <div className="flex items-center gap-2 pb-2 border-b border-slate-800">
                    <Badge variant="blue" className="capitalize">{group.className}</Badge>
                    <span className="text-xs text-slate-400">({group.subjects.length} Subjects)</span>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
                    {group.subjects.map((subj) => {
                      const Icon = getSubjectIcon(subj.name);
                      const label = `${subj.name} · ${subj.academic_class_name || group.className}`;

                      return (
                        <Card
                          key={subj.id}
                          hoverEffect
                          onClick={() => setSelectedSubject(subj)}
                          className="cursor-pointer space-y-4 bg-slate-900 border-slate-800 hover:border-emerald-500/50 p-6"
                        >
                          <div className="w-12 h-12 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 flex items-center justify-center">
                            <Icon className="w-6 h-6" />
                          </div>
                          <div>
                            <h3 className="font-extrabold text-base text-slate-100">{label}</h3>
                            <p className="text-xs text-slate-400 mt-1 line-clamp-2">
                              {subj.description || `Practice Problems for ${subj.name}`}
                            </p>
                          </div>
                          <div className="pt-3 border-t border-slate-800 flex items-center justify-between text-xs font-bold text-emerald-400">
                            <span>Select Subject</span>
                            <ChevronRight className="w-4 h-4" />
                          </div>
                        </Card>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
