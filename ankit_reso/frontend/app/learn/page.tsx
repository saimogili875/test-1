'use client';

import React, { useState, useEffect, useMemo, useCallback } from 'react';
import Link from 'next/link';
import { useEnrollment } from '@/hooks/use-enrollment';
import { useActiveCourse } from '@/hooks/use-active-course';
import { CourseSwitcher } from '@/components/courses/CourseSwitcher';
import { useAuth } from '@/hooks/use-auth';
import { apiClient, ApiError } from '@/lib/api-client';
import { asList } from '@/lib/api-utils';
import { HlsVideoPlayer } from '@/components/video/hls-player';
import {
  BookOpen,
  CheckCircle2,
  ChevronRight,
  PlayCircle,
  ArrowLeft,
  Atom,
  FlaskConical,
  Calculator,
  Sparkles,
  Lock,
  Loader2,
  AlertCircle,
  ThumbsUp,
  MessageSquare,
  Send,
  Trash2,
  Maximize2,
  Minimize2,
  RefreshCw,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';

interface ApiSubject {
  id: string;
  name: string;
  slug: string;
  subject_label?: string;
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

interface ApiLecture {
  id: string;
  title: string;
  description: string;
  lecture_number: number;
  duration_seconds: number;
  is_published: boolean;
  video_url?: string;
}

export default function LearnPage() {
  const { user } = useAuth();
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
  const [activeLecture, setActiveLecture] = useState<ApiLecture | null>(null);

  // Data states
  const [subjects, setSubjects] = useState<ApiSubject[]>([]);
  const [chapters, setChapters] = useState<ApiChapter[]>([]);
  const [lectures, setLectures] = useState<ApiLecture[]>([]);
  const [playbackData, setPlaybackData] = useState<{
    video_id?: string;
    manifest_url?: string;
    vtt_url?: string;
    poster_url?: string;
    youtube_video_id?: string;
    status?: string;
    error_message?: string;
    last_position_seconds?: number;
    duration_seconds?: number;
    completed?: boolean;
    likes_count?: number;
    user_liked?: boolean;
  } | null>(null);
  const [videoError, setVideoError] = useState<string | null>(null);
  const [playbackRetryKey, setPlaybackRetryKey] = useState(0);
  const [theatreMode, setTheatreMode] = useState(false);

  // Social: likes & comments
  const [liked, setLiked] = useState(false);
  const [likesCount, setLikesCount] = useState(0);
  const [comments, setComments] = useState<Array<{
    id: string;
    author_name: string;
    author_role: string;
    body: string;
    can_delete: boolean;
    created_at: string;
    replies: Array<{
      id: string;
      author_name: string;
      author_role: string;
      body: string;
      can_delete: boolean;
      created_at: string;
    }>;
  }>>([]);
  const [commentInput, setCommentInput] = useState('');
  const [replyToId, setReplyToId] = useState<string | null>(null);
  const [isPostingComment, setIsPostingComment] = useState(false);

  // Up next / Upcoming chapter + 5s autoplay countdown
  const [upcomingChapter, setUpcomingChapter] = useState<{
    chapter: ApiChapter;
    firstLecture: ApiLecture | null;
  } | null>(null);
  const [autoPlayCountdown, setAutoPlayCountdown] = useState<number | null>(null);

  const [completedLectures, setCompletedLectures] = useState<Record<string, boolean>>({});

  // Loading states
  const [isLoadingSubjects, setIsLoadingSubjects] = useState(false);
  const [isLoadingChapters, setIsLoadingChapters] = useState(false);
  const [isLoadingLectures, setIsLoadingLectures] = useState(false);
  const [isLoadingVideo, setIsLoadingVideo] = useState(false);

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
        console.warn('Failed to load course subjects:', err);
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

  // 3. Fetch Lectures when chapter selected
  useEffect(() => {
    if (!selectedChapter) {
      setLectures([]);
      return;
    }

    let isMounted = true;
    setIsLoadingLectures(true);
    const courseQuery = activeCourse?.id ? `?course=${activeCourse.id}` : '';
    apiClient.get<ApiLecture[]>(`/academics/chapters/${selectedChapter.id}/lectures/${courseQuery}`)
      .then((data) => {
        if (!isMounted) return;
        setLectures(asList<ApiLecture>(data));
      })
      .catch((err) => {
        console.warn('Failed to load lectures:', err);
        if (isMounted) setLectures([]);
      })
      .finally(() => {
        if (isMounted) setIsLoadingLectures(false);
      });

    return () => {
      isMounted = false;
    };
  }, [selectedChapter, activeCourse?.id]);

  const activeLectureId = activeLecture?.id;
  const handleProgressUpdate = useCallback(
    (_watched: number, _lastPos: number, pct: number) => {
      if (pct >= 90 && activeLectureId) {
        setCompletedLectures((prev) => ({ ...prev, [activeLectureId]: true }));
      }
    },
    [activeLectureId]
  );

  // 4. Fetch Secure Playback data when lecture is active
  useEffect(() => {
    if (!activeLecture) {
      setPlaybackData(null);
      setVideoError(null);
      setComments([]);
      setAutoPlayCountdown(null);
      return;
    }

    let isMounted = true;
    setIsLoadingVideo(true);
    setVideoError(null);
    setAutoPlayCountdown(null);

    apiClient.get<{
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
      duration_seconds?: number;
      completed?: boolean;
      likes_count?: number;
      user_liked?: boolean;
    }>(`/content/lectures/${activeLecture.id}/playback/`)
      .then((data) => {
        if (!isMounted) return;
        const isPendingProcessing =
          data.playback_state === 'processing' ||
          data.status === 'QUEUED' ||
          data.status === 'UPLOADED' ||
          data.status === 'PROCESSING';
        const resolvedManifestUrl =
          data.manifest_url || (!isPendingProcessing ? data.fallback_url : undefined);
        setPlaybackData({
          ...data,
          manifest_url: resolvedManifestUrl,
        });
        setLiked(Boolean(data.user_liked));
        setLikesCount(data.likes_count || 0);
        if (data.completed) {
          setCompletedLectures((prev) => ({ ...prev, [activeLecture.id]: true }));
        }
        if (data.status === 'FAILED' || data.playback_state === 'failed') {
          setVideoError(data.error_message || 'Video processing failed. Please contact support.');
        } else if (data.playback_state === 'streaming_not_configured' && !resolvedManifestUrl) {
          setVideoError('Video streaming is not configured yet. Please contact support.');
        } else if (
          (data.playback_state === 'processing' ||
            data.status === 'QUEUED' ||
            data.status === 'UPLOADED' ||
            data.status === 'PROCESSING') &&
          !resolvedManifestUrl &&
          !data.youtube_video_id
        ) {
          setVideoError('This video is being processed. Please check back soon.');
        } else if (!resolvedManifestUrl && !data.youtube_video_id) {
          setVideoError('No playable stream is linked to this lecture yet.');
        }
        const commentTarget = data.video_id || activeLecture.id;
        apiClient.get<{ results?: typeof comments } | typeof comments>(`/content/videos/${commentTarget}/comments/`)
          .then((cData) => {
            if (!isMounted) return;
            setComments(Array.isArray(cData) ? cData : (cData?.results || []));
          })
          .catch(() => {
            if (isMounted) setComments([]);
          });
      })
      .catch((err: unknown) => {
        const statusCode = err instanceof ApiError ? err.status : 0;
        const apiMsg = err instanceof Error ? err.message : '';
        if (statusCode === 403) {
          if (isMounted) {
            setPlaybackData(null);
            setVideoError(apiMsg || 'You must be enrolled in this course to watch this lecture.');
          }
          return;
        }
        if (statusCode === 401) {
          if (isMounted) {
            setPlaybackData(null);
            setVideoError('Please sign in to watch this lecture.');
          }
          return;
        }
        // Fallback to legacy endpoint if playback not yet available
        apiClient.get<{ video_url?: string; r2_url?: string }>(`/content/lectures/${activeLecture.id}/video/`)
          .then((fallback) => {
            if (!isMounted) return;
            const url = fallback?.video_url || fallback?.r2_url || '';
            const isYt = url.includes('youtube.com') || url.includes('youtu.be');
            if (!url) {
              setPlaybackData(null);
              setVideoError('No video has been uploaded for this lecture yet.');
              return;
            }
            setPlaybackData({
              video_id: activeLecture.id,
              manifest_url: isYt ? undefined : url,
              youtube_video_id: isYt ? url : undefined,
            });
          })
          .catch((fallbackErr: unknown) => {
            if (!isMounted) return;
            setPlaybackData(null);
            const fbStatus = fallbackErr instanceof ApiError ? fallbackErr.status : statusCode;
            if (fbStatus === 403) {
              setVideoError('You must be enrolled in this course to watch this lecture.');
            } else if (fbStatus === 404) {
              setVideoError('No video has been uploaded for this lecture yet.');
            } else {
              setVideoError(
                (fallbackErr instanceof Error ? fallbackErr.message : '') ||
                apiMsg ||
                'Unable to load lecture video. Please retry.'
              );
            }
          });
      })
      .finally(() => {
        if (isMounted) setIsLoadingVideo(false);
      });

    return () => {
      isMounted = false;
    };
  }, [activeLecture, playbackRetryKey]);

  // 4b. Compute Upcoming Chapter when on last lecture or all lectures in chapter are complete
  useEffect(() => {
    if (!selectedChapter || chapters.length === 0) {
      setUpcomingChapter(null);
      return;
    }
    const sortedChapters = [...chapters].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
    const chapIdx = sortedChapters.findIndex((c) => c.id === selectedChapter.id);
    if (chapIdx < 0 || chapIdx >= sortedChapters.length - 1) {
      setUpcomingChapter(null);
      return;
    }
    const nextChap = sortedChapters[chapIdx + 1];
    let active = true;
    apiClient.get<ApiLecture[]>(`/academics/chapters/${nextChap.id}/lectures/`)
      .then((res) => {
        if (!active) return;
        const list = asList<ApiLecture>(res);
        setUpcomingChapter({ chapter: nextChap, firstLecture: list[0] || null });
      })
      .catch(() => {
        if (active) setUpcomingChapter({ chapter: nextChap, firstLecture: null });
      });
    return () => {
      active = false;
    };
  }, [selectedChapter, chapters]);

  // 4c. 5-second cancelable autoplay countdown
  useEffect(() => {
    if (autoPlayCountdown === null) return;
    if (autoPlayCountdown <= 0) {
      setAutoPlayCountdown(null);
      const idx = lectures.findIndex((l) => l.id === activeLecture?.id);
      if (idx >= 0 && idx < lectures.length - 1) {
        setActiveLecture(lectures[idx + 1]);
      } else if (upcomingChapter?.firstLecture) {
        setSelectedChapter(upcomingChapter.chapter);
        setActiveLecture(upcomingChapter.firstLecture);
      }
      return;
    }
    const timer = setTimeout(() => {
      setAutoPlayCountdown((prev) => (prev !== null ? prev - 1 : null));
    }, 1000);
    return () => clearTimeout(timer);
  }, [autoPlayCountdown, lectures, activeLecture, upcomingChapter]);

  const toggleComplete = async (lectureId: string) => {
    const nextStatus = !completedLectures[lectureId];
    setCompletedLectures((prev) => ({ ...prev, [lectureId]: nextStatus }));
    try {
      await apiClient.post('/progress/video/', {
        lecture_id: lectureId,
        watched_seconds: activeLecture?.duration_seconds || 120,
        completed: nextStatus,
      });
    } catch {
      // Non-blocking progress persistence
    }
  };

  const handleVideoEnded = async () => {
    if (!activeLecture) return;
    setCompletedLectures((prev) => ({ ...prev, [activeLecture.id]: true }));
    const idx = lectures.findIndex((l) => l.id === activeLecture.id);
    if ((idx >= 0 && idx < lectures.length - 1) || upcomingChapter?.firstLecture) {
      setAutoPlayCountdown(5);
    }
    try {
      await apiClient.post('/progress/video/', {
        lecture_id: activeLecture.id,
        watched_seconds: activeLecture.duration_seconds || 1800,
        completed: true,
      });
    } catch {
      // Non-blocking
    }
  };

  const handleToggleLike = async () => {
    const targetId = playbackData?.video_id || activeLecture?.id;
    if (!targetId) return;
    const prevLiked = liked;
    const prevCount = likesCount;
    setLiked(!prevLiked);
    setLikesCount(prevLiked ? Math.max(0, prevCount - 1) : prevCount + 1);
    try {
      const res = await apiClient.post<{ liked: boolean; likes_count: number }>(`/content/videos/${targetId}/like/`, {});
      setLiked(res.liked);
      setLikesCount(res.likes_count);
    } catch {
      setLiked(prevLiked);
      setLikesCount(prevCount);
    }
  };

  const handlePostComment = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetId = playbackData?.video_id || activeLecture?.id;
    if (!targetId || !commentInput.trim()) return;
    setIsPostingComment(true);
    try {
      const created = await apiClient.post<(typeof comments)[0]>(`/content/videos/${targetId}/comments/`, {
        body: commentInput.trim(),
        parent_id: replyToId,
      });
      if (replyToId) {
        setComments((prev) =>
          prev.map((c) =>
            c.id === replyToId ? { ...c, replies: [...(c.replies || []), created] } : c
          )
        );
      } else {
        setComments((prev) => [created, ...prev]);
      }
      setCommentInput('');
      setReplyToId(null);
    } catch {
      // ignore
    } finally {
      setIsPostingComment(false);
    }
  };

  const handleDeleteComment = async (commentId: string, parentId?: string) => {
    try {
      await apiClient.delete(`/content/comments/${commentId}/`);
      if (parentId) {
        setComments((prev) =>
          prev.map((c) =>
            c.id === parentId
              ? { ...c, replies: (c.replies || []).filter((r) => r.id !== commentId) }
              : c
          )
        );
      } else {
        setComments((prev) => prev.filter((c) => c.id !== commentId));
      }
    } catch {
      // ignore
    }
  };

  const getSubjectIcon = (name: string) => {
    const lower = name.toLowerCase();
    if (lower.includes('phys')) return Atom;
    if (lower.includes('chem')) return FlaskConical;
    return Calculator;
  };

  const formatDuration = (seconds: number) => {
    if (!seconds) return '—';
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins}m ${secs > 0 ? `${secs}s` : ''}`;
  };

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
            <span className="text-slate-200 font-semibold">Learn</span>
            {selectedSubject && (
              <>
                <ChevronRight className="w-3 h-3 text-slate-600" />
                <span>{selectedSubject.subject_label || selectedSubject.name}</span>
              </>
            )}
            {selectedChapter && (
              <>
                <ChevronRight className="w-3 h-3 text-slate-600" />
                <span className="truncate max-w-[140px]">{selectedChapter.name}</span>
              </>
            )}
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-100 flex items-center gap-2">
            <span>Learn & Video Lectures</span>
            <Sparkles className="w-4 h-4 text-blue-400" />
          </h1>
        </div>

        {selectedCourse && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              if (activeLecture) setActiveLecture(null);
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
          setActiveLecture(null);
        }}
        isEnrolledInAny={isEnrolledInAny}
        enrolledCount={enrolledCount}
      />

      {/* VIEW 1: NOT ENROLLED */}
      {!enrolled ? (
        <div className="space-y-6">
          <Card className="p-8 text-center space-y-4 max-w-2xl mx-auto border-blue-900/40 bg-slate-900/90 shadow-2xl">
            <div className="w-14 h-14 rounded-2xl bg-amber-500/10 border border-amber-500/20 text-amber-400 flex items-center justify-center mx-auto shadow-inner">
              <Lock className="w-7 h-7" />
            </div>
            <div className="space-y-2">
              <Badge variant="blue">Courses Catalog</Badge>
              <h2 className="text-2xl font-extrabold text-white">Select a Course to Unlock</h2>
              <p className="text-xs sm:text-sm text-slate-300 max-w-md mx-auto leading-relaxed">
                You are currently previewing available courses. Enroll in a course to unlock all video lectures, chapter notes, and mock tests.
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
                  <p className="text-xs text-slate-400 line-clamp-2">{c.description || 'Structured JEE syllabus concepts'}</p>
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
      ) : activeLecture && selectedChapter ? (
        /* VIEW 6: VIDEO PLAYER VIEW (Player + Likes/Comments + Right Sidebar Up Next) */
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 max-w-7xl mx-auto">
          <div className={theatreMode ? 'lg:col-span-12 space-y-5' : 'lg:col-span-8 space-y-5'}>
            <div className="relative w-full">
              {isLoadingVideo ? (
                <div className="rounded-2xl overflow-hidden bg-black border border-slate-800 shadow-2xl aspect-video flex flex-col items-center justify-center gap-2 text-slate-400">
                  <Loader2 className="w-8 h-8 animate-spin text-blue-500" />
                  <span className="text-xs">Connecting to secure video stream...</span>
                </div>
              ) : !videoError && playbackData && (playbackData.manifest_url || playbackData.youtube_video_id) ? (
                <HlsVideoPlayer
                  videoId={playbackData.video_id}
                  lectureId={activeLecture.id}
                  title={activeLecture.title}
                  manifestUrl={playbackData.manifest_url}
                  youtubeVideoId={playbackData.youtube_video_id}
                  posterUrl={playbackData.poster_url}
                  vttUrl={playbackData.vtt_url}
                  initialPositionSeconds={playbackData.last_position_seconds || 0}
                  durationSeconds={playbackData.duration_seconds || activeLecture.duration_seconds}
                  watermarkText={user?.student_profile?.student_code || user?.email || ''}
                  onEnded={handleVideoEnded}
                  onProgressUpdate={handleProgressUpdate}
                />
              ) : (
                <div className="rounded-2xl overflow-hidden bg-slate-950 border border-slate-800 shadow-2xl aspect-video flex flex-col items-center justify-center text-center p-8 space-y-3">
                  <AlertCircle className="w-9 h-9 text-amber-500 mx-auto" />
                  <p className="text-sm font-semibold text-slate-100">
                    {videoError || 'No video media linked to this lecture yet'}
                  </p>
                  <p className="text-xs text-slate-400 max-w-md">
                    If you recently enrolled or this video was just uploaded, try refreshing the stream.
                  </p>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setPlaybackRetryKey((k) => k + 1)}
                    className="gap-1.5 text-xs border-slate-700 text-slate-200 hover:bg-slate-900"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                    <span>Retry Stream</span>
                  </Button>
                </div>
              )}

              {autoPlayCountdown !== null && (
                <div className="mt-3 p-3 rounded-xl bg-blue-950/70 border border-blue-800/70 flex items-center justify-between gap-3 text-xs text-blue-100">
                  <span>
                    Up next starting in <strong>{autoPlayCountdown}s</strong>...
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setAutoPlayCountdown(null)}
                      className="h-7 px-2.5 text-xs border-blue-700 text-blue-100 hover:bg-blue-900"
                    >
                      Cancel
                    </Button>
                    <Button
                      size="sm"
                      onClick={() => setAutoPlayCountdown(0)}
                      className="h-7 px-2.5 text-xs bg-blue-600 hover:bg-blue-500 text-white"
                    >
                      Play Now
                    </Button>
                  </div>
                </div>
              )}
            </div>

            <Card className="space-y-4 bg-slate-900 border-slate-800 p-5">
              <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 pb-4 border-b border-slate-800">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <Badge variant="blue">Lecture {activeLecture.lecture_number}</Badge>
                    <span className="text-xs text-slate-400 font-mono">
                      {formatDuration(activeLecture.duration_seconds)}
                    </span>
                  </div>
                  <h2 className="text-xl font-extrabold text-white">{activeLecture.title}</h2>
                  <p className="text-xs text-slate-400">{activeLecture.description || 'No description provided.'}</p>
                </div>

                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <Button
                    variant={liked ? 'primary' : 'outline'}
                    size="sm"
                    onClick={handleToggleLike}
                    className={`gap-1.5 text-xs font-semibold ${liked ? 'bg-blue-600 hover:bg-blue-500 text-white' : 'border-slate-700 text-slate-200'}`}
                  >
                    <ThumbsUp className="w-3.5 h-3.5" />
                    <span>{likesCount}</span>
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setTheatreMode((t) => !t)}
                    className="gap-1.5 text-xs border-slate-700 text-slate-200"
                    title="Toggle Theatre Mode"
                  >
                    {theatreMode ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
                    <span className="hidden sm:inline">{theatreMode ? 'Default' : 'Theatre'}</span>
                  </Button>
                  <Button
                    variant={completedLectures[activeLecture.id] ? 'secondary' : 'primary'}
                    size="sm"
                    onClick={() => toggleComplete(activeLecture.id)}
                    className="gap-1.5 text-xs font-semibold"
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    <span>{completedLectures[activeLecture.id] ? 'Completed ✓' : 'Mark Completed'}</span>
                  </Button>
                </div>
              </div>

              <div className="flex items-center justify-between pt-1 gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    const idx = lectures.findIndex((l) => l.id === activeLecture.id);
                    if (idx > 0) setActiveLecture(lectures[idx - 1]);
                  }}
                  disabled={lectures.findIndex((l) => l.id === activeLecture.id) <= 0}
                  className="text-xs border-slate-800 text-slate-300"
                >
                  ← Previous
                </Button>

                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setSelectedChapter(null)}
                  className="text-xs border-slate-800 text-slate-300"
                >
                  Back to Chapters
                </Button>

                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    const idx = lectures.findIndex((l) => l.id === activeLecture.id);
                    if (idx >= 0 && idx < lectures.length - 1) setActiveLecture(lectures[idx + 1]);
                  }}
                  disabled={lectures.findIndex((l) => l.id === activeLecture.id) >= lectures.length - 1}
                  className="text-xs border-slate-800 text-slate-300"
                >
                  Next →
                </Button>
              </div>
            </Card>

            {/* Comments Section */}
            <Card className="p-5 bg-slate-900 border-slate-800 space-y-4">
              <div className="flex items-center gap-2 border-b border-slate-800 pb-3">
                <MessageSquare className="w-4 h-4 text-blue-400" />
                <h3 className="text-sm font-bold text-slate-100">
                  Class Discussion ({comments.length})
                </h3>
              </div>

              <form onSubmit={handlePostComment} className="space-y-2">
                {replyToId && (
                  <div className="flex items-center justify-between text-[11px] text-blue-300 bg-blue-950/50 px-2.5 py-1 rounded-lg">
                    <span>Replying to comment</span>
                    <button type="button" onClick={() => setReplyToId(null)} className="underline">
                      Cancel
                    </button>
                  </div>
                )}
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={commentInput}
                    onChange={(e) => setCommentInput(e.target.value)}
                    placeholder={replyToId ? 'Write a reply...' : 'Ask a question or leave a comment...'}
                    maxLength={2000}
                    className="flex-1 bg-slate-950 border border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-100 focus:outline-none focus:border-blue-500"
                  />
                  <Button
                    type="submit"
                    size="sm"
                    disabled={isPostingComment || !commentInput.trim()}
                    className="gap-1.5 text-xs bg-blue-600 hover:bg-blue-500 text-white"
                  >
                    <Send className="w-3.5 h-3.5" />
                    <span>Post</span>
                  </Button>
                </div>
              </form>

              {comments.length === 0 ? (
                <p className="text-xs text-slate-500 py-2">No comments yet. Start the discussion!</p>
              ) : (
                <div className="space-y-3">
                  {comments.map((comment) => (
                    <div key={comment.id} className="p-3 rounded-xl bg-slate-950/70 border border-slate-800/80 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 text-xs">
                          <span className="font-bold text-slate-200">{comment.author_name}</span>
                          {comment.author_role === 'ADMIN' && (
                            <Badge variant="blue" className="text-[10px] py-0 px-1.5">Faculty</Badge>
                          )}
                          <span className="text-[11px] text-slate-500">
                            {new Date(comment.created_at).toLocaleDateString()}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setReplyToId(comment.id)}
                            className="text-[11px] text-blue-400 hover:underline"
                          >
                            Reply
                          </button>
                          {comment.can_delete && (
                            <button
                              type="button"
                              onClick={() => handleDeleteComment(comment.id)}
                              className="text-slate-500 hover:text-rose-400"
                              title="Delete comment"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      </div>
                      <p className="text-xs text-slate-300 leading-relaxed">{comment.body}</p>

                      {comment.replies && comment.replies.length > 0 && (
                        <div className="pl-3 border-l border-slate-800 space-y-2 pt-1">
                          {comment.replies.map((reply) => (
                            <div key={reply.id} className="text-xs space-y-0.5">
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-semibold text-slate-200">{reply.author_name}</span>
                                {reply.can_delete && (
                                  <button
                                    type="button"
                                    onClick={() => handleDeleteComment(reply.id, comment.id)}
                                    className="text-slate-500 hover:text-rose-400"
                                  >
                                    <Trash2 className="w-3 h-3" />
                                  </button>
                                )}
                              </div>
                              <p className="text-slate-400">{reply.body}</p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          {/* Right Sidebar: Up Next in Chapter + Upcoming Chapter */}
          <div className={theatreMode ? 'lg:col-span-12 space-y-4' : 'lg:col-span-4 space-y-4'}>
            <Card className="p-4 bg-slate-900 border-slate-800 space-y-3">
              <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">Up Next</h3>
                  <p className="text-[11px] text-slate-500 truncate max-w-[240px]">{selectedChapter.name}</p>
                </div>
                <span className="text-[11px] font-mono text-slate-400">
                  {lectures.filter((l) => completedLectures[l.id]).length}/{lectures.length} done
                </span>
              </div>

              <div className="flex lg:flex-col gap-2 overflow-x-auto lg:overflow-y-auto lg:max-h-[420px] pb-1">
                {lectures.map((lec) => {
                  const isCurrent = lec.id === activeLecture.id;
                  const isDone = Boolean(completedLectures[lec.id]);
                  return (
                    <button
                      key={lec.id}
                      type="button"
                      onClick={() => setActiveLecture(lec)}
                      className={`min-w-[220px] lg:min-w-0 w-full text-left p-2.5 rounded-xl border transition-all flex items-start gap-2.5 ${isCurrent
                        ? 'bg-blue-600/15 border-blue-500/50 text-white'
                        : 'bg-slate-950/60 border-slate-800/80 text-slate-300 hover:border-slate-700'
                        }`}
                    >
                      <div className="mt-0.5 shrink-0">
                        {isDone ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                        ) : (
                          <PlayCircle className={`w-4 h-4 ${isCurrent ? 'text-blue-400' : 'text-slate-500'}`} />
                        )}
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-xs font-semibold line-clamp-2">
                          {lec.lecture_number}. {lec.title}
                        </p>
                        <span className="text-[10px] font-mono text-slate-500">
                          {formatDuration(lec.duration_seconds)}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>

              {upcomingChapter && (
                lectures.every((l) => completedLectures[l.id]) ||
                lectures.findIndex((l) => l.id === activeLecture.id) === lectures.length - 1
              ) && (
                  <div className="pt-3 border-t border-slate-800 space-y-2">
                    <p className="text-[11px] font-bold uppercase tracking-wider text-amber-400">
                      Upcoming chapter: &ldquo;{upcomingChapter.chapter.name}&rdquo;
                    </p>
                    {upcomingChapter.firstLecture ? (
                      <div className="p-2.5 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
                        <p className="text-xs font-semibold text-slate-200 line-clamp-1">
                          {upcomingChapter.firstLecture.lecture_number}. {upcomingChapter.firstLecture.title}
                        </p>
                        <Button
                          size="sm"
                          onClick={() => {
                            setSelectedChapter(upcomingChapter.chapter);
                            setActiveLecture(upcomingChapter.firstLecture);
                          }}
                          className="w-full text-xs bg-blue-600 hover:bg-blue-500 text-white"
                        >
                          Start next chapter
                        </Button>
                      </div>
                    ) : (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setActiveLecture(null);
                          setSelectedChapter(upcomingChapter.chapter);
                        }}
                        className="w-full text-xs border-slate-700 text-slate-200"
                      >
                        Open next chapter
                      </Button>
                    )}
                  </div>
                )}
            </Card>
          </div>
        </div>
      ) : selectedChapter ? (
        /* VIEW 5: LECTURES LIST IN CHAPTER */
        <div className="space-y-6">
          <div className="flex items-center justify-between">
            <div>
              <Badge variant="blue">{selectedSubject?.name}</Badge>
              <h2 className="text-xl font-extrabold text-white mt-1">
                {selectedChapter.name}
              </h2>
              <p className="text-xs text-slate-400">{selectedChapter.description || 'Select a lecture to stream video'}</p>
            </div>
          </div>

          {isLoadingLectures ? (
            <div className="flex items-center justify-center min-h-[200px]">
              <Loader2 className="w-8 h-8 text-blue-500 animate-spin" />
            </div>
          ) : lectures.length === 0 ? (
            <Card className="p-8 text-center space-y-2 bg-slate-900 border-slate-800">
              <BookOpen className="w-8 h-8 text-slate-500 mx-auto" />
              <h3 className="text-sm font-bold text-slate-200">No lectures added yet</h3>
              <p className="text-xs text-slate-400">Lectures for this chapter will appear here once added by faculty.</p>
            </Card>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {lectures.map((lecture) => (
                <Card
                  key={lecture.id}
                  hoverEffect
                  onClick={() => setActiveLecture(lecture)}
                  className="cursor-pointer space-y-3 bg-slate-900 border-slate-800 hover:border-blue-500/50"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="w-10 h-10 rounded-xl bg-blue-500/10 border border-blue-500/20 text-blue-400 flex items-center justify-center shrink-0">
                      <PlayCircle className="w-5 h-5" />
                    </div>
                    <div className="flex items-center gap-2">
                      {completedLectures[lecture.id] && (
                        <span className="text-[10px] bg-emerald-950 text-emerald-400 border border-emerald-800 px-2 py-0.5 rounded-full font-bold">
                          Completed ✓
                        </span>
                      )}
                      <span className="text-xs text-slate-400 font-mono">
                        {formatDuration(lecture.duration_seconds)}
                      </span>
                    </div>
                  </div>

                  <div>
                    <h4 className="font-bold text-sm text-slate-100">
                      Lecture {lecture.lecture_number}: {lecture.title}
                    </h4>
                    <p className="text-xs text-slate-400 line-clamp-2 mt-0.5">{lecture.description}</p>
                  </div>

                  <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between text-xs font-semibold text-blue-400">
                    <span>Watch Lecture</span>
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
            <p className="text-xs text-slate-400">Select a chapter to access video lectures</p>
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
                  className="cursor-pointer space-y-3 bg-slate-900 border-slate-800 hover:border-blue-500/50"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-extrabold text-blue-400 bg-blue-950 px-2.5 py-1 rounded-lg border border-blue-900">
                      Chapter {idx + 1}
                    </span>
                  </div>

                  <div>
                    <h4 className="font-bold text-base text-slate-100">{chap.name}</h4>
                    <p className="text-xs text-slate-400 mt-1 line-clamp-2">{chap.description || 'Structured syllabus concepts'}</p>
                  </div>

                  <div className="pt-3 border-t border-slate-800/80 flex items-center justify-between text-xs font-bold text-blue-400">
                    <span>View Lectures</span>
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
            <h2 className="text-xl font-extrabold text-white">Course Syllabus & Subjects</h2>
            <p className="text-xs text-slate-400">Select a subject to explore chapter video lectures and concept playlists</p>
          </div>

          {isLoadingSubjects ? (
            <div className="flex items-center justify-center min-h-[200px]">
              <Loader2 className="w-8 h-8 text-blue-500 animate-spin" />
            </div>
          ) : groupedSubjects.length === 0 ? (
            <Card className="p-8 text-center space-y-3 bg-slate-900 border-slate-800 max-w-md mx-auto">
              <BookOpen className="w-8 h-8 text-slate-500 mx-auto" />
              <h3 className="text-sm font-bold text-slate-200">No subjects assigned</h3>
              <p className="text-xs text-slate-400">No subjects found for this course syllabus yet.</p>
              <Link href="/courses">
                <Button size="sm" className="bg-blue-600 hover:bg-blue-500 text-white text-xs">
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
                          className="cursor-pointer space-y-4 bg-slate-900 border-slate-800 hover:border-blue-500/50 p-6"
                        >
                          <div className="w-12 h-12 rounded-xl bg-blue-500/10 border border-blue-500/20 text-blue-400 flex items-center justify-center">
                            <Icon className="w-6 h-6" />
                          </div>
                          <div>
                            <h3 className="font-extrabold text-base text-slate-100">{label}</h3>
                            <p className="text-xs text-slate-400 mt-1 line-clamp-2">
                              {subj.description || `Master concepts in ${subj.name}`}
                            </p>
                          </div>
                          <div className="pt-3 border-t border-slate-800 flex items-center justify-between text-xs font-bold text-blue-400">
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
