'use client';

import React, { useEffect, useState, useCallback, Suspense } from 'react';
import {
  Calendar,
  Plus,
  Clock,
  Trash2,
  Edit2,
  CheckCircle,
  AlertCircle,
  ExternalLink,
  Loader2,
  Radio,
  Video,
  PlayCircle,
  Search,
  X,
} from 'lucide-react';
import { apiClient, ApiError } from '@/lib/api-client';
import { asList } from '@/lib/api-utils';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { useAdminCourse, CourseHeader } from '@/components/admin';

interface CourseOption {
  id: string;
  title: string;
  slug: string;
}

interface SubjectOption {
  id: number;
  name: string;
  subject_label?: string;
  class_name?: string;
}

interface ChapterOption {
  id: string;
  name: string;
}

interface TestOption {
  id: string;
  title: string;
}

interface DPPOption {
  id: string;
  title: string;
}

interface LectureOption {
  id: string;
  title: string;
}

interface VideoOption {
  id: string;
  title: string;
  video_source_type?: string;
  duration_seconds?: number;
  status?: string;
}

interface StudentOption {
  id: string;
  email: string;
  username: string;
  first_name?: string;
  last_name?: string;
}

interface ScheduleEventItem {
  id: string;
  course?: string | null;
  course_title?: string | null;
  student?: string | null;
  student_email?: string | null;
  student_name?: string | null;
  event_type: 'EXAM' | 'PRACTICE_DEADLINE' | 'RECORDED_CLASS' | 'LIVE_CLASS' | 'OTHER';
  live_platform?: 'YOUTUBE_LIVE' | 'ZOOM' | 'MEET' | 'OTHER';
  title: string;
  description: string;
  subject?: number;
  subject_name?: string;
  subject_label?: string;
  class_name?: string;
  exam_name?: string;
  chapter?: string;
  chapter_name?: string;
  start_time: string;
  end_time?: string;
  link: string;
  recording_video?: string | null;
  recording_video_title?: string | null;
  recording_video_details?: {
    id: string;
    title: string;
    duration_seconds?: number;
    source_type?: string;
    status?: string;
  } | null;
  test?: string;
  test_title?: string;
  dpp?: string;
  dpp_title?: string;
  lecture?: string;
  lecture_title?: string;
  is_published: boolean;
  created_at: string;
}

function extractYouTubeId(urlOrId: string): string {
  const clean = urlOrId.trim();
  const match = clean.match(/(?:youtu\.be\/|youtube\.com\/(?:embed\/|v\/|watch\?v=|watch\?.+&v=))([\w-]{11})/);
  if (match) return match[1];
  if (/^[\w-]{11}$/.test(clean)) return clean;
  return clean;
}

function AdminScheduleContent() {
  const { courseId, course, courses: adminCourses, clear, setCourse } = useAdminCourse();
  const [events, setEvents] = useState<ScheduleEventItem[]>([]);

  // Options
  const [courses, setCourses] = useState<CourseOption[]>([]);
  const [students, setStudents] = useState<StudentOption[]>([]);
  const [subjects, setSubjects] = useState<SubjectOption[]>([]);
  const [chapters, setChapters] = useState<ChapterOption[]>([]);
  const [tests, setTests] = useState<TestOption[]>([]);
  const [dpps, setDpps] = useState<DPPOption[]>([]);
  const [lectures, setLectures] = useState<LectureOption[]>([]);
  const [videoLibrary, setVideoLibrary] = useState<VideoOption[]>([]);

  const [isLoading, setIsLoading] = useState(true);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  // Event Modal
  const [isEventModalOpen, setIsEventModalOpen] = useState(false);
  const [isSavingEvent, setIsSavingEvent] = useState(false);
  const [editingEventId, setEditingEventId] = useState<string | null>(null);
  const [eventFormData, setEventFormData] = useState({
    targetMode: 'COURSE' as 'COURSE' | 'STUDENT',
    course: '',
    student: '',
    event_type: 'LIVE_CLASS' as ScheduleEventItem['event_type'],
    live_platform: 'ZOOM' as 'YOUTUBE_LIVE' | 'ZOOM' | 'MEET' | 'OTHER',
    title: '',
    description: '',
    subject: '' as string | number,
    chapter: '',
    start_time: '',
    end_time: '',
    link: '',
    recording_video: '',
    test: '',
    dpp: '',
    lecture: '',
    is_published: true,
  });

  // Attach Recording Modal
  const [attachModalEvent, setAttachModalEvent] = useState<ScheduleEventItem | null>(null);
  const [recordingTab, setRecordingTab] = useState<'LIBRARY' | 'YOUTUBE'>('LIBRARY');
  const [selectedVideoId, setSelectedVideoId] = useState<string>('');
  const [videoSearchQuery, setVideoSearchQuery] = useState<string>('');
  const [ytTitle, setYtTitle] = useState<string>('');
  const [ytUrl, setYtUrl] = useState<string>('');
  const [isSavingRecording, setIsSavingRecording] = useState<boolean>(false);

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    try {
      const query = courseId ? `?course=${courseId}` : '';
      const [evRes, optRes, vidRes, stuRes] = await Promise.all([
        apiClient.get<ScheduleEventItem[]>(`/admin-panel/schedule/${query}`),
        apiClient.get<{
          courses: CourseOption[];
          subjects: SubjectOption[];
          chapters: ChapterOption[];
          tests: TestOption[];
          dpps: DPPOption[];
          lectures: LectureOption[];
        }>(`/admin-panel/options/${query}`),
        apiClient.get<{ results: VideoOption[] } | VideoOption[]>('/admin-panel/videos/?page_size=100').catch(() => null),
        apiClient.get<StudentOption[]>('/admin-panel/students/?page_size=100').catch(() => []),
      ]);

      setEvents(asList<ScheduleEventItem>(evRes));
      setCourses(optRes?.courses || []);
      setStudents(asList<StudentOption>(stuRes));
      setSubjects(optRes?.subjects || []);
      setChapters(optRes?.chapters || []);
      setTests(optRes?.tests || []);
      setDpps(optRes?.dpps || []);
      setLectures(optRes?.lectures || []);

      if (vidRes) {
        setVideoLibrary(asList<VideoOption>(vidRes));
      }
    } catch (err: unknown) {
      console.error('[Admin Schedule fetchData error]', err);
      const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Failed to load schedule items.';
      setFeedback({ type: 'error', message: msg });
    } finally {
      setIsLoading(false);
    }
  }, [courseId]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const toLocalInputDateTime = (d?: string | Date) => {
    const dt = d ? new Date(d) : new Date();
    const offset = dt.getTimezoneOffset() * 60000;
    return new Date(dt.getTime() - offset).toISOString().slice(0, 16);
  };

  const openCreateEventModal = () => {
    setEditingEventId(null);
    const now = new Date();
    setEventFormData({
      targetMode: 'COURSE',
      course: courseId || (courses.length > 0 ? courses[0].id : ''),
      student: students.length > 0 ? students[0].id : '',
      event_type: 'LIVE_CLASS',
      live_platform: 'ZOOM',
      title: '',
      description: '',
      subject: '',
      chapter: '',
      start_time: toLocalInputDateTime(now),
      end_time: toLocalInputDateTime(new Date(now.getTime() + 60 * 60000)),
      link: 'https://',
      recording_video: '',
      test: '',
      dpp: '',
      lecture: '',
      is_published: true,
    });
    setIsEventModalOpen(true);
  };

  const openEditEventModal = (item: ScheduleEventItem) => {
    setEditingEventId(item.id);
    setEventFormData({
      targetMode: item.student && !item.course ? 'STUDENT' : 'COURSE',
      course: item.course || '',
      student: item.student || '',
      event_type: item.event_type,
      live_platform: item.live_platform || 'OTHER',
      title: item.title,
      description: item.description || '',
      subject: item.subject || '',
      chapter: item.chapter || '',
      start_time: toLocalInputDateTime(item.start_time),
      end_time: item.end_time ? toLocalInputDateTime(item.end_time) : '',
      link: item.link || '',
      recording_video: item.recording_video || '',
      test: item.test || '',
      dpp: item.dpp || '',
      lecture: item.lecture || '',
      is_published: item.is_published,
    });
    setIsEventModalOpen(true);
  };

  const handleSaveEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetOk = eventFormData.targetMode === 'COURSE' ? !!eventFormData.course : !!eventFormData.student;
    if (!eventFormData.title.trim() || !targetOk || !eventFormData.start_time) {
      setFeedback({ type: 'error', message: 'Title, Target (Course or Student), and Start time are required.' });
      return;
    }

    if (eventFormData.event_type === 'LIVE_CLASS') {
      const cleanLink = eventFormData.link.trim().toLowerCase();
      if (!cleanLink.startsWith('https://') || cleanLink.startsWith('javascript:') || cleanLink.startsWith('data:')) {
        setFeedback({ type: 'error', message: 'A secure https:// link is required for Live Classes.' });
        return;
      }
    }

    // Auto default end_time if missing
    let finalEndTime = eventFormData.end_time;
    if (!finalEndTime && eventFormData.start_time) {
      const s = new Date(eventFormData.start_time);
      finalEndTime = toLocalInputDateTime(new Date(s.getTime() + 60 * 60000));
    }

    if (finalEndTime && new Date(finalEndTime) <= new Date(eventFormData.start_time)) {
      setFeedback({ type: 'error', message: 'End time must be after start time.' });
      return;
    }

    setIsSavingEvent(true);
    try {
      const payload = {
        course: eventFormData.targetMode === 'COURSE' ? eventFormData.course : null,
        student: eventFormData.targetMode === 'STUDENT' ? eventFormData.student : null,
        event_type: eventFormData.event_type,
        live_platform: eventFormData.event_type === 'LIVE_CLASS' ? eventFormData.live_platform : 'OTHER',
        title: eventFormData.title.trim(),
        description: eventFormData.description.trim(),
        subject: eventFormData.subject || null,
        chapter: eventFormData.chapter || null,
        start_time: new Date(eventFormData.start_time).toISOString(),
        end_time: finalEndTime ? new Date(finalEndTime).toISOString() : null,
        link: eventFormData.link.trim(),
        recording_video: eventFormData.recording_video || null,
        test: eventFormData.test || null,
        dpp: eventFormData.dpp || null,
        lecture: eventFormData.lecture || null,
        is_published: eventFormData.is_published,
      };

      if (editingEventId) {
        await apiClient.patch(`/admin-panel/schedule/${editingEventId}/`, payload);
        setFeedback({ type: 'success', message: 'Schedule event updated.' });
      } else {
        await apiClient.post('/admin-panel/schedule/', payload);
        setFeedback({ type: 'success', message: 'Schedule event published.' });
      }
      setIsEventModalOpen(false);
      fetchData();
    } catch (err: unknown) {
      const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Failed to save event.';
      setFeedback({ type: 'error', message: msg });
    } finally {
      setIsSavingEvent(false);
    }
  };

  const handleDeleteEvent = async (id: string) => {
    if (!confirm('Are you sure you want to delete this schedule event?')) return;
    try {
      await apiClient.delete(`/admin-panel/schedule/${id}/`);
      setFeedback({ type: 'success', message: 'Schedule event deleted.' });
      fetchData();
    } catch (err: unknown) {
      setFeedback({ type: 'error', message: err instanceof Error ? err.message : 'Failed to delete event.' });
    }
  };

  const openAttachModal = (ev: ScheduleEventItem) => {
    setAttachModalEvent(ev);
    setSelectedVideoId(ev.recording_video || '');
    setVideoSearchQuery('');
    setYtTitle(ev.title ? `${ev.title} - Recording` : '');
    setYtUrl('');
    setRecordingTab('LIBRARY');
  };

  const handleSaveRecording = async () => {
    if (!attachModalEvent) return;
    setIsSavingRecording(true);
    try {
      let targetVideoId = selectedVideoId;

      if (recordingTab === 'YOUTUBE') {
        if (!ytUrl.trim()) {
          setFeedback({ type: 'error', message: 'Please provide a YouTube video URL or ID.' });
          setIsSavingRecording(false);
          return;
        }
        const ytid = extractYouTubeId(ytUrl);
        const newVideoRes = await apiClient.post<{ id: string }>('/admin-panel/videos/', {
          title: ytTitle.trim() || `${attachModalEvent.title} (Live Recording)`,
          video_source_type: 'YOUTUBE',
          youtube_video_id: ytid,
          status: 'READY',
          is_published: true,
        });
        targetVideoId = newVideoRes.id;
      }

      await apiClient.post(`/admin-panel/schedule/${attachModalEvent.id}/attach-recording/`, {
        video_id: targetVideoId || null,
      });

      setFeedback({
        type: 'success',
        message: targetVideoId ? 'Recording attached to schedule event.' : 'Recording detached.',
      });
      setAttachModalEvent(null);
      fetchData();
    } catch (err: unknown) {
      const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Failed to save recording.';
      setFeedback({ type: 'error', message: msg });
    } finally {
      setIsSavingRecording(false);
    }
  };

  const filteredVideos = videoLibrary.filter((v) =>
    v.title.toLowerCase().includes(videoSearchQuery.toLowerCase())
  );

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-100 flex items-center gap-2">
            <Calendar className="w-6 h-6 text-brand-400" />
            Schedule & Live Classes
          </h1>
          <p className="text-sm text-slate-400">
            Manage live lectures, recorded releases, exam milestones, and timetables.
          </p>
        </div>

        <Button
          onClick={openCreateEventModal}
          className="bg-brand-500 hover:bg-brand-600 text-white flex items-center gap-2 shadow-lg shadow-brand-500/20"
        >
          <Plus className="w-4 h-4" />
          <span>New Timetable Event</span>
        </Button>
      </div>

      {/* FEEDBACK ALERT */}
      {feedback && (
        <div
          className={`p-4 rounded-xl flex items-center justify-between gap-3 text-sm animate-in fade-in ${
            feedback.type === 'success'
              ? 'bg-emerald-500/10 border border-emerald-500/30 text-emerald-300'
              : 'bg-rose-500/10 border border-rose-500/30 text-rose-300'
          }`}
        >
          <div className="flex items-center gap-2">
            {feedback.type === 'success' ? (
              <CheckCircle className="w-4 h-4 shrink-0" />
            ) : (
              <AlertCircle className="w-4 h-4 shrink-0" />
            )}
            <span>{feedback.message}</span>
          </div>
          <button
            onClick={() => setFeedback(null)}
            className="text-xs opacity-70 hover:opacity-100 transition-opacity"
          >
            ✕
          </button>
        </div>
      )}

      {/* COURSE SELECTOR BAR */}
      <div className="space-y-3">
        <div className="flex items-center gap-2 overflow-x-auto pb-1 scrollbar-thin">
          <button
            type="button"
            onClick={clear}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-all ${
              !courseId
                ? 'bg-brand-500 text-white shadow'
                : 'bg-slate-900/80 text-slate-400 hover:text-slate-200 border border-slate-800'
            }`}
          >
            All Courses
          </button>
          {adminCourses.map((c) => {
            const isSelected = courseId === c.id;
            return (
              <button
                key={c.id}
                type="button"
                onClick={() => setCourse(c)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-all flex items-center gap-1.5 ${
                  isSelected
                    ? 'bg-amber-500/20 text-amber-300 border border-amber-500/30 shadow'
                    : 'bg-slate-900/80 text-slate-400 hover:text-slate-200 border border-slate-800'
                }`}
              >
                <span>{c.title}</span>
                {c.exam_name && (
                  <span className="text-[10px] px-1 rounded bg-slate-800 text-slate-300">
                    {c.exam_name}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        {courseId && course && (
          <CourseHeader
            course={course}
            onBack={clear}
            subtitle="Showing scheduled events, live classes, test dates, and deadlines for this course."
          />
        )}
      </div>

      {/* SCHEDULE EVENTS CARD */}
      <Card className="bg-slate-900/50 border-slate-800 overflow-hidden">
        {isLoading ? (
          <div className="p-12 flex justify-center text-slate-400 gap-2">
            <Loader2 className="w-6 h-6 animate-spin text-brand-400" />
            <span>Loading schedule events...</span>
          </div>
        ) : events.length === 0 ? (
          <div className="p-12 text-center text-slate-400">
            <Calendar className="w-12 h-12 mx-auto mb-3 opacity-30 text-brand-400" />
            <p className="text-base font-medium text-slate-300">No timetable events added</p>
            <p className="text-xs text-slate-500 mt-1">Add live classes, exam dates, practice deadlines, or assignments.</p>
          </div>
        ) : (
          <div className="divide-y divide-slate-800">
            {events.map((ev) => {
              const isLive = ev.event_type === 'LIVE_CLASS';
              const hasRecording = Boolean(ev.recording_video);

              return (
                <div
                  key={ev.id}
                  className="p-5 hover:bg-slate-800/20 transition-colors flex flex-col lg:flex-row lg:items-center justify-between gap-4"
                >
                  <div className="space-y-2 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <Badge
                        variant="outline"
                        className={
                          ev.event_type === 'LIVE_CLASS'
                            ? 'border-rose-500/50 text-rose-400 bg-rose-500/10 flex items-center gap-1 font-semibold'
                            : ev.event_type === 'EXAM'
                            ? 'border-purple-500/40 text-purple-400 bg-purple-500/10'
                            : ev.event_type === 'PRACTICE_DEADLINE'
                            ? 'border-amber-500/40 text-amber-400 bg-amber-500/10'
                            : ev.event_type === 'RECORDED_CLASS'
                            ? 'border-blue-500/40 text-blue-400 bg-blue-500/10'
                            : 'border-slate-500/40 text-slate-400 bg-slate-500/10'
                        }
                      >
                        {isLive && <Radio className="w-3 h-3 animate-pulse text-rose-400" />}
                        {ev.event_type.replace('_', ' ')}
                      </Badge>

                      {isLive && ev.live_platform && (
                        <Badge variant="outline" className="border-slate-700 bg-slate-900 text-slate-300 text-[11px]">
                          {ev.live_platform.replace('_', ' ')}
                        </Badge>
                      )}

                      <Badge variant="outline" className="border-slate-800 bg-slate-950 text-slate-300 text-xs">
                        {ev.student_name || ev.student_email
                          ? `Student: ${ev.student_name || ev.student_email}`
                          : `Course: ${ev.course_title || 'General'}`}
                      </Badge>

                      {(ev.subject_label || ev.subject_name) && (
                        <span className="text-xs text-brand-400 font-semibold">{ev.subject_label || ev.subject_name}</span>
                      )}
                    </div>

                    <h3 className="text-base font-bold text-slate-100 flex items-center gap-2">
                      <span>{ev.title}</span>
                    </h3>
                    {ev.description && <p className="text-xs text-slate-400">{ev.description}</p>}

                    <div className="flex items-center gap-4 text-xs text-slate-400 pt-1 flex-wrap font-mono">
                      <span className="flex items-center gap-1 text-slate-300">
                        <Clock className="w-3.5 h-3.5 text-brand-400" />
                        {new Date(ev.start_time).toLocaleString('en-IN', {
                          dateStyle: 'medium',
                          timeStyle: 'short',
                        })}
                        {ev.end_time && ` - ${new Date(ev.end_time).toLocaleTimeString('en-IN', { timeStyle: 'short' })}`}
                      </span>

                      {ev.link && (
                        <span className="text-brand-400 flex items-center gap-1 font-sans">
                          <ExternalLink className="w-3 h-3" /> {ev.link}
                        </span>
                      )}
                    </div>

                    {/* RECORDING STATUS BADGE */}
                    {hasRecording ? (
                      <div className="pt-1 flex items-center gap-2">
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                          <PlayCircle className="w-3.5 h-3.5" />
                          <span>Recording: {ev.recording_video_title || 'Attached'}</span>
                        </span>
                        <button
                          type="button"
                          onClick={() => openAttachModal(ev)}
                          className="text-xs text-slate-400 hover:text-slate-200 underline"
                        >
                          Change
                        </button>
                      </div>
                    ) : isLive ? (
                      <div className="pt-1">
                        <button
                          type="button"
                          onClick={() => openAttachModal(ev)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition-colors"
                        >
                          <Video className="w-3.5 h-3.5 text-blue-400" />
                          <span>Attach Recording</span>
                        </button>
                      </div>
                    ) : null}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => openAttachModal(ev)}
                      title="Attach or manage lecture recording"
                      className="h-8 px-2 text-slate-400 hover:text-slate-100 flex items-center gap-1 text-xs"
                    >
                      <Video className="w-3.5 h-3.5" />
                      <span className="hidden sm:inline">Recording</span>
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => openEditEventModal(ev)}
                      className="h-8 w-8 p-0 text-slate-400 hover:text-slate-100"
                    >
                      <Edit2 className="w-4 h-4" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => handleDeleteEvent(ev.id)}
                      className="h-8 w-8 p-0 text-rose-400 hover:text-rose-300 hover:bg-rose-500/10"
                    >
                      <Trash2 className="w-4 h-4" />
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      {/* ATTACH RECORDING MODAL */}
      {attachModalEvent && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-800 rounded-xl w-full max-w-xl max-h-[90vh] flex flex-col shadow-2xl">
            <div className="p-6 border-b border-slate-800 flex items-center justify-between">
              <div>
                <h2 className="text-lg font-bold text-slate-100 flex items-center gap-2">
                  <Video className="w-5 h-5 text-blue-400" />
                  Attach Lecture Recording
                </h2>
                <p className="text-xs text-slate-400 mt-0.5 truncate max-w-md">
                  {attachModalEvent.title} ({attachModalEvent.course_title})
                </p>
              </div>
              <button
                onClick={() => setAttachModalEvent(null)}
                className="text-slate-400 hover:text-slate-200"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 space-y-4 flex-1 overflow-y-auto">
              <div className="flex border-b border-slate-800 pb-2 gap-4 text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => setRecordingTab('LIBRARY')}
                  className={`pb-1 border-b-2 transition-all ${
                    recordingTab === 'LIBRARY'
                      ? 'border-brand-500 text-brand-400'
                      : 'border-transparent text-slate-400 hover:text-slate-200'
                  }`}
                >
                  Choose from Video Library
                </button>
                <button
                  type="button"
                  onClick={() => setRecordingTab('YOUTUBE')}
                  className={`pb-1 border-b-2 transition-all ${
                    recordingTab === 'YOUTUBE'
                      ? 'border-brand-500 text-brand-400'
                      : 'border-transparent text-slate-400 hover:text-slate-200'
                  }`}
                >
                  Add YouTube Recording URL
                </button>
              </div>

              {recordingTab === 'LIBRARY' ? (
                <div className="space-y-3">
                  <div className="relative">
                    <Search className="w-4 h-4 absolute left-3 top-3 text-slate-500" />
                    <input
                      type="text"
                      placeholder="Search existing videos..."
                      value={videoSearchQuery}
                      onChange={(e) => setVideoSearchQuery(e.target.value)}
                      className="w-full bg-slate-950 border border-slate-800 rounded-lg pl-9 pr-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                    />
                  </div>

                  <div className="max-h-60 overflow-y-auto space-y-1.5 border border-slate-800 rounded-lg p-2 bg-slate-950/60">
                    <div
                      onClick={() => setSelectedVideoId('')}
                      className={`p-2.5 rounded-md cursor-pointer text-xs flex items-center justify-between transition-colors ${
                        !selectedVideoId
                          ? 'bg-rose-500/10 text-rose-300 border border-rose-500/30'
                          : 'text-slate-400 hover:bg-slate-800/50'
                      }`}
                    >
                      <span>No recording attached (Detach)</span>
                      {!selectedVideoId && <CheckCircle className="w-3.5 h-3.5" />}
                    </div>

                    {filteredVideos.map((v) => {
                      const isSelected = selectedVideoId === v.id;
                      return (
                        <div
                          key={v.id}
                          onClick={() => setSelectedVideoId(v.id)}
                          className={`p-2.5 rounded-md cursor-pointer text-xs flex items-center justify-between transition-colors ${
                            isSelected
                              ? 'bg-brand-500/20 text-brand-300 border border-brand-500/40 font-semibold'
                              : 'text-slate-200 hover:bg-slate-800/50'
                          }`}
                        >
                          <div className="truncate pr-2">
                            <p className="truncate font-medium">{v.title}</p>
                            <span className="text-[10px] text-slate-500 font-mono">
                              {v.video_source_type || 'VIDEO'} • {v.status || 'READY'}
                            </span>
                          </div>
                          {isSelected && <CheckCircle className="w-4 h-4 text-brand-400 shrink-0" />}
                        </div>
                      );
                    })}

                    {filteredVideos.length === 0 && (
                      <p className="p-4 text-center text-xs text-slate-500">No matching videos in library.</p>
                    )}
                  </div>
                </div>
              ) : (
                <div className="space-y-4">
                  <div>
                    <label className="block text-xs font-medium text-slate-300 mb-1">
                      YouTube Video URL or 11-char Video ID *
                    </label>
                    <input
                      type="text"
                      placeholder="https://www.youtube.com/watch?v=... or youtu.be/..."
                      value={ytUrl}
                      onChange={(e) => setYtUrl(e.target.value)}
                      className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 font-mono focus:outline-none focus:border-brand-500"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-slate-300 mb-1">
                      Recording Title
                    </label>
                    <input
                      type="text"
                      value={ytTitle}
                      onChange={(e) => setYtTitle(e.target.value)}
                      className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                    />
                  </div>
                </div>
              )}
            </div>

            <div className="p-6 border-t border-slate-800 flex justify-end gap-3">
              <Button
                variant="outline"
                onClick={() => setAttachModalEvent(null)}
                className="border-slate-800 text-slate-300"
              >
                Cancel
              </Button>
              <Button
                onClick={handleSaveRecording}
                disabled={isSavingRecording}
                className="bg-brand-500 hover:bg-brand-600 text-white"
              >
                {isSavingRecording && <Loader2 className="w-4 h-4 mr-2 animate-spin" />}
                Save Recording Link
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* TIMETABLE EVENT MODAL */}
      {isEventModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-800 rounded-xl w-full max-w-xl max-h-[90vh] flex flex-col shadow-2xl">
            <div className="p-6 border-b border-slate-800 flex items-center justify-between">
              <h2 className="text-lg font-bold text-slate-100 flex items-center gap-2">
                <Calendar className="w-5 h-5 text-brand-400" />
                {editingEventId ? 'Edit Timetable Event' : 'Add Timetable Event'}
              </h2>
              <button onClick={() => setIsEventModalOpen(false)} className="text-slate-400 hover:text-slate-200">✕</button>
            </div>

            <form onSubmit={handleSaveEvent} className="p-6 overflow-y-auto space-y-4 flex-1">
              <div className="space-y-2">
                <label className="block text-xs font-medium text-slate-300">Schedule Target *</label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setEventFormData({ ...eventFormData, targetMode: 'COURSE' })}
                    className={`py-2 px-3 rounded-lg text-xs font-semibold border ${
                      eventFormData.targetMode === 'COURSE'
                        ? 'bg-brand-600 text-white border-brand-500'
                        : 'bg-slate-950 text-slate-400 border-slate-800'
                    }`}
                  >
                    Course
                  </button>
                  <button
                    type="button"
                    onClick={() => setEventFormData({ ...eventFormData, targetMode: 'STUDENT' })}
                    className={`py-2 px-3 rounded-lg text-xs font-semibold border ${
                      eventFormData.targetMode === 'STUDENT'
                        ? 'bg-brand-600 text-white border-brand-500'
                        : 'bg-slate-950 text-slate-400 border-slate-800'
                    }`}
                  >
                    Individual Student
                  </button>
                </div>

                {eventFormData.targetMode === 'COURSE' ? (
                  <select
                    required
                    value={eventFormData.course}
                    onChange={(e) => setEventFormData({ ...eventFormData, course: e.target.value })}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                  >
                    <option value="">Select Course...</option>
                    {courses.map((c) => (
                      <option key={c.id} value={c.id}>{c.title}</option>
                    ))}
                  </select>
                ) : (
                  <select
                    required
                    value={eventFormData.student}
                    onChange={(e) => setEventFormData({ ...eventFormData, student: e.target.value })}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                  >
                    <option value="">Select Student...</option>
                    {students.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.first_name || s.username} ({s.email})
                      </option>
                    ))}
                  </select>
                )}
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1">Event Type *</label>
                <select
                  value={eventFormData.event_type}
                  onChange={(e) => {
                    const t = e.target.value as ScheduleEventItem['event_type'];
                    let defaultLink = '';
                    if (t === 'LIVE_CLASS') defaultLink = 'https://';
                    else if (t === 'EXAM') defaultLink = '/tests';
                    else if (t === 'PRACTICE_DEADLINE') defaultLink = '/practice';
                    else if (t === 'RECORDED_CLASS') defaultLink = '/learn';
                    setEventFormData({ ...eventFormData, event_type: t, link: defaultLink });
                  }}
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                >
                  <option value="LIVE_CLASS">🔴 Live Class (Interactive Meeting)</option>
                  <option value="RECORDED_CLASS">Recorded Class Release</option>
                  <option value="EXAM">Exam / Mock Test</option>
                  <option value="PRACTICE_DEADLINE">Practice / DPP Deadline</option>
                  <option value="OTHER">Assignment / Custom Event</option>
                </select>
              </div>

              {/* LIVE CLASS PLATFORM */}
              {eventFormData.event_type === 'LIVE_CLASS' && (
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">
                    Live Stream Platform *
                  </label>
                  <select
                    value={eventFormData.live_platform}
                    onChange={(e) =>
                      setEventFormData({
                        ...eventFormData,
                        live_platform: e.target.value as 'YOUTUBE_LIVE' | 'ZOOM' | 'MEET' | 'OTHER',
                      })
                    }
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                  >
                    <option value="ZOOM">Zoom Meeting</option>
                    <option value="YOUTUBE_LIVE">YouTube Live Stream</option>
                    <option value="MEET">Google Meet</option>
                    <option value="OTHER">Other Meeting Platform</option>
                  </select>
                </div>
              )}

              {/* Automatic entity linking dropdowns */}
              {eventFormData.event_type === 'EXAM' && (
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Link Mock Test (Auto-sets title & link)</label>
                  <select
                    value={eventFormData.test}
                    onChange={(e) => {
                      const tId = e.target.value;
                      const matched = tests.find((t) => t.id === tId);
                      setEventFormData({
                        ...eventFormData,
                        test: tId,
                        title: matched ? matched.title : eventFormData.title,
                        link: '/tests',
                      });
                    }}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                  >
                    <option value="">Select published CBT test...</option>
                    {tests.map((t) => (
                      <option key={t.id} value={t.id}>{t.title}</option>
                    ))}
                  </select>
                </div>
              )}

              {eventFormData.event_type === 'PRACTICE_DEADLINE' && (
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Link Practice DPP (Auto-sets title & link)</label>
                  <select
                    value={eventFormData.dpp}
                    onChange={(e) => {
                      const dId = e.target.value;
                      const matched = dpps.find((d) => d.id === dId);
                      setEventFormData({
                        ...eventFormData,
                        dpp: dId,
                        title: matched ? matched.title : eventFormData.title,
                        link: '/practice',
                      });
                    }}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                  >
                    <option value="">Select published DPP...</option>
                    {dpps.map((d) => (
                      <option key={d.id} value={d.id}>{d.title}</option>
                    ))}
                  </select>
                </div>
              )}

              {eventFormData.event_type === 'RECORDED_CLASS' && (
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Link Lecture (Auto-sets title & link)</label>
                  <select
                    value={eventFormData.lecture}
                    onChange={(e) => {
                      const lId = e.target.value;
                      const matched = lectures.find((l) => l.id === lId);
                      setEventFormData({
                        ...eventFormData,
                        lecture: lId,
                        title: matched ? matched.title : eventFormData.title,
                        link: '/learn',
                      });
                    }}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                  >
                    <option value="">Select lecture...</option>
                    {lectures.map((l) => (
                      <option key={l.id} value={l.id}>{l.title}</option>
                    ))}
                  </select>
                </div>
              )}

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1">Event Title *</label>
                <input
                  type="text"
                  required
                  value={eventFormData.title}
                  onChange={(e) => setEventFormData({ ...eventFormData, title: e.target.value })}
                  placeholder={
                    eventFormData.event_type === 'LIVE_CLASS'
                      ? 'e.g. Vectors & 3D Geometry: Live Class 01'
                      : 'e.g. Physics Part Test 1 Due'
                  }
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1">Description</label>
                <textarea
                  rows={2}
                  value={eventFormData.description}
                  onChange={(e) => setEventFormData({ ...eventFormData, description: e.target.value })}
                  placeholder="Optional agenda or preparation notes for students"
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Subject (Optional)</label>
                  <select
                    value={eventFormData.subject}
                    onChange={(e) => setEventFormData({ ...eventFormData, subject: e.target.value })}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                  >
                    <option value="">General Academic</option>
                    {subjects.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.subject_label || (s.class_name ? `${s.class_name} · ${s.name}` : s.name)}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Chapter (Optional)</label>
                  <select
                    value={eventFormData.chapter}
                    onChange={(e) => setEventFormData({ ...eventFormData, chapter: e.target.value })}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                  >
                    <option value="">No Chapter Linked</option>
                    {chapters.map((c) => (
                      <option key={c.id} value={c.id}>{c.name}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Start Date & Time *</label>
                  <input
                    type="datetime-local"
                    required
                    value={eventFormData.start_time}
                    onChange={(e) => {
                      const newStart = e.target.value;
                      let updatedEnd = eventFormData.end_time;
                      if (!updatedEnd && newStart) {
                        const s = new Date(newStart);
                        updatedEnd = toLocalInputDateTime(new Date(s.getTime() + 60 * 60000));
                      }
                      setEventFormData({ ...eventFormData, start_time: newStart, end_time: updatedEnd });
                    }}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">End Time (Defaults to start + 60m)</label>
                  <input
                    type="datetime-local"
                    value={eventFormData.end_time}
                    onChange={(e) => setEventFormData({ ...eventFormData, end_time: e.target.value })}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 focus:outline-none focus:border-brand-500"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1">
                  {eventFormData.event_type === 'LIVE_CLASS'
                    ? 'Meeting URL (Secure https:// link) *'
                    : 'Action Link (e.g. /tests or /practice)'}
                </label>
                <input
                  type="text"
                  required={eventFormData.event_type === 'LIVE_CLASS'}
                  value={eventFormData.link}
                  onChange={(e) => setEventFormData({ ...eventFormData, link: e.target.value })}
                  placeholder={
                    eventFormData.event_type === 'LIVE_CLASS'
                      ? 'https://zoom.us/j/... or https://meet.google.com/...'
                      : '/tests'
                  }
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-sm text-slate-100 font-mono focus:outline-none focus:border-brand-500"
                />
                {eventFormData.event_type === 'LIVE_CLASS' && (
                  <p className="text-[11px] text-slate-500 mt-1">
                    Protected: actively enrolled students see this link starting 15 minutes before class.
                  </p>
                )}
              </div>

              <div className="flex items-center gap-2 pt-2">
                <input
                  type="checkbox"
                  id="ev_published"
                  checked={eventFormData.is_published}
                  onChange={(e) => setEventFormData({ ...eventFormData, is_published: e.target.checked })}
                  className="w-4 h-4 rounded border-slate-800 bg-slate-950 text-brand-500"
                />
                <label htmlFor="ev_published" className="text-xs text-slate-300 cursor-pointer">
                  Publish to student schedule timetable
                </label>
              </div>

              <div className="pt-4 border-t border-slate-800 flex justify-end gap-3">
                <Button type="button" variant="outline" onClick={() => setIsEventModalOpen(false)} className="border-slate-800 text-slate-300">
                  Cancel
                </Button>
                <Button type="submit" disabled={isSavingEvent} className="bg-brand-500 hover:bg-brand-600 text-white">
                  {isSavingEvent && <Loader2 className="w-4 h-4 mr-2 animate-spin" />}
                  {editingEventId ? 'Update Event' : 'Save Event'}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

export default function AdminSchedulePage() {
  return (
    <Suspense fallback={<div className="p-16 text-center text-slate-400">Loading schedule...</div>}>
      <AdminScheduleContent />
    </Suspense>
  );
}
