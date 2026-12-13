'use client';

import React, { useEffect, useState, useCallback, useRef, Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import {
  GraduationCap,
  Plus,
  Search,
  Edit2,
  Trash2,
  ArrowLeft,
  ChevronRight,
  ChevronDown,
  Layers,
  BookOpen,
  FileText,
  Video,
  HelpCircle,
  CheckCircle,
  AlertCircle,
  Loader2,
  Eye,
  Lock,
  Unlock,
  MapPin,
  Save,
  X,
  Upload,
  MessageCircle,
  Globe,
  ArrowRight,
  Check,
} from 'lucide-react';
import { apiClient, ApiError } from '@/lib/api-client';
import { asList, fetchAllPages } from '@/lib/api-utils';
import { getSafeLectureNumber, validateLectureSubmission } from '@/lib/lecture-form-helpers';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ConfirmDialog } from '@/components/admin/confirm-dialog';
import { CourseImageUploader } from '@/components/admin/CourseImageUploader';
import { FileUploader, AssetDetails } from '@/components/admin/FileUploader';
import {
  LocationPickerModal,
  LocationPickerResult,
  CourseTreeClass,
  CourseTreeResponse,
} from '@/components/admin/LocationPickerModal';
import { SecureDocumentViewer } from '@/components/viewer/SecureDocumentViewer';
import { useVideoUpload } from '@/hooks/use-video-upload';
import { ChapterOrderPanel } from '@/components/admin/courses/ChapterOrderPanel';
import { HomePageCoursesPanel } from '@/components/admin/courses/HomePageCoursesPanel';
import { OrderAndDisplayPanel } from '@/components/admin/courses/OrderAndDisplayPanel';

interface CourseItem {
  id: string;
  title: string;
  slug: string;
  subtitle?: string;
  description?: string;
  thumbnail_url?: string;
  price: string | number;
  original_price?: string | number | null;
  exam?: string | null;
  exam_name?: string;
  category?: string | null;
  category_name?: string;
  is_published: boolean;
  allow_self_enrollment: boolean;
  classes: string[];
  classes_names?: string[];
  enrolled_count: number;
}

interface AcademicClassOption {
  id: string;
  name: string;
  code: string;
}

interface ExamOption {
  id: string;
  name: string;
}

interface CategoryOption {
  id: string;
  name: string;
  slug?: string;
  tagline?: string;
  badge?: string;
  subtitle?: string;
  access_label?: string;
  highlight_title?: string;
  highlight_price?: string;
  image_url?: string;
  cta_label?: string;
  cta_url?: string;
  secondary_cta_label?: string;
  secondary_cta_url?: string;
  order?: number;
  is_published?: boolean;
  features?: CourseFeatureItem[];
}

interface CourseFeatureItem {
  id?: string;
  text: string;
  order?: number;
}

interface CourseAddonItem {
  id?: string;
  title: string;
  description?: string;
  price: string | number;
  addon_type: 'MODULE' | 'ADDON' | 'TEST_SERIES' | 'BOOK';
  order?: number;
}

interface ModuleOrNoteItem {
  id: string;
  title: string;
  description?: string;
  order: number;
  is_published: boolean;
  is_free_preview: boolean;
  resolved_section_type?: 'MODULES' | 'SHORT_NOTES' | string;
  pdf_asset?: string | null;
  pdf_asset_details?: AssetDetails | null;
  chapter?: string | null;
  subject?: number | null;
}

interface LectureItem {
  id: string;
  course?: string | null;
  chapter: string;
  chapter_name?: string;
  lecture_number: number;
  title: string;
  description?: string;
  is_published: boolean;
  video?: {
    id: string;
    title: string;
    video_source_type: string;
    youtube_video_id?: string;
    status?: string;
    processing_progress?: number;
    error_message?: string;
    hls_ready?: boolean;
    used_in_courses_label?: string;
  } | null;
}

interface DPPItem {
  id: string;
  course?: string | null;
  chapter: string;
  chapter_name?: string;
  dpp_number: number;
  title: string;
  description?: string;
  duration_minutes: number;
  is_published: boolean;
  questions_count: number;
  dpp_questions?: Array<{ question: string }>;
}

interface QuestionSummary {
  id: string;
  question_text: string;
  question_type: string;
  difficulty: string;
  chapter?: string | null;
  chapter_name?: string;
}

type ChapterTab = 'MODULES' | 'LECTURES' | 'DPP' | 'SHORT_NOTES';

function AdminCoursesWorkspace() {
  const searchParams = useSearchParams();
  const initialCourseId = searchParams.get('course') || '';

  // Course List State
  const [courses, setCourses] = useState<CourseItem[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [isLoadingCourses, setIsLoadingCourses] = useState(true);
  const [selectedCourse, setSelectedCourse] = useState<CourseItem | null>(null);
  const [workspaceTab, setWorkspaceTab] = useState<'overview' | 'content' | 'chapter-order' | 'home-courses' | 'ordering'>('overview');
  const [showChapterOrderView, setShowChapterOrderView] = useState(false);
  const [showHomeCoursesView, setShowHomeCoursesView] = useState(false);
  const [showOrderingView, setShowOrderingView] = useState(false);

  // Shared Options
  const [classOptions, setClassOptions] = useState<AcademicClassOption[]>([]);
  const [examOptions, setExamOptions] = useState<ExamOption[]>([]);
  const [categoryOptions, setCategoryOptions] = useState<CategoryOption[]>([]);
  const [allQuestions, setAllQuestions] = useState<QuestionSummary[]>([]);

  // Homepage Categories Modal
  const [isCategoriesModalOpen, setIsCategoriesModalOpen] = useState(false);
  const [categoriesFull, setCategoriesFull] = useState<CategoryOption[]>([]);
  const [editingCat, setEditingCat] = useState<CategoryOption | null>(null);
  const [isSavingCat, setIsSavingCat] = useState(false);
  const [catFeaturesDraft, setCatFeaturesDraft] = useState<CourseFeatureItem[]>([]);
  const [catOriginalFeatureIds, setCatOriginalFeatureIds] = useState<string[]>([]);
  const [catRedirectMode, setCatRedirectMode] = useState<'course' | 'whatsapp' | 'custom'>('custom');
  const [catWaPhone, setCatWaPhone] = useState('919382557693');
  const [catWaText, setCatWaText] = useState('Hi, I want fee details and enrolment for this course');
  const [deleteCatTarget, setDeleteCatTarget] = useState<CategoryOption | null>(null);
  const [isDeletingCat, setIsDeletingCat] = useState(false);

  const openCategoryEditor = (cat: CategoryOption | null) => {
    const target: CategoryOption = cat || {
      id: '',
      name: '',
      badge: '',
      tagline: '',
      cta_label: 'Explore Courses',
      cta_url: '',
      order: categoriesFull.length + 1,
      is_published: true,
      features: [],
    };
    setEditingCat(target);
    const feats = (target.features || []).map((f, idx) => ({
      id: f.id,
      text: f.text,
      order: f.order ?? idx + 1,
    }));
    setCatFeaturesDraft(feats);
    setCatOriginalFeatureIds(feats.map((f) => f.id).filter((id): id is string => Boolean(id)));

    const url = target.cta_url || '';
    if (url.includes('wa.me/')) {
      setCatRedirectMode('whatsapp');
      const match = url.match(/wa\.me\/(\d+)(?:\?text=(.*))?/);
      setCatWaPhone(match?.[1] || '919382557693');
      setCatWaText(match?.[2] ? decodeURIComponent(match[2]) : 'Hi, I want fee details and enrolment for this course');
    } else if (url.startsWith('/courses/')) {
      setCatRedirectMode('course');
    } else {
      setCatRedirectMode('custom');
    }
  };

  const handleDeleteCategory = async () => {
    if (!deleteCatTarget) return;
    setIsDeletingCat(true);
    try {
      await apiClient.delete(`/admin-panel/course-categories/${deleteCatTarget.id}/`);
      const res = await apiClient.get<{ results?: CategoryOption[] } | CategoryOption[]>(
        '/admin-panel/course-categories/'
      );
      const list = asList<CategoryOption>(res);
      setCategoriesFull(list);
      setCategoryOptions(list);
      setDeleteCatTarget(null);
      showFeedback('success', 'Homepage category removed.');
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to remove category.');
    } finally {
      setIsDeletingCat(false);
    }
  };

  // Course Features & Add-ons (Modules / Optional Add-ons)
  const [courseFeatures, setCourseFeatures] = useState<CourseFeatureItem[]>([]);
  const [courseAddons, setCourseAddons] = useState<CourseAddonItem[]>([]);

  // Overview Form State
  const [overviewForm, setOverviewForm] = useState({
    title: '',
    subtitle: '',
    description: '',
    price: '0',
    original_price: '',
    exam: '',
    category: '',
    thumbnail_url: '',
    is_published: false,
    allow_self_enrollment: true,
    classes: [] as string[],
  });
  const [isNewCourseModalOpen, setIsNewCourseModalOpen] = useState(false);
  const [newCourseForm, setNewCourseForm] = useState({
    title: '',
    price: '0',
    classes: [] as string[],
    is_published: false,
  });
  const [isSavingOverview, setIsSavingOverview] = useState(false);
  const [isUploadingCover, setIsUploadingCover] = useState(false);

  // Content Tree & Selected Chapter State
  const [courseTree, setCourseTree] = useState<CourseTreeClass[]>([]);
  const [isLoadingTree, setIsLoadingTree] = useState(false);
  const [expandedClasses, setExpandedClasses] = useState<Record<string, boolean>>({});
  const [expandedSubjects, setExpandedSubjects] = useState<Record<number, boolean>>({});
  const [selectedLoc, setSelectedLoc] = useState<LocationPickerResult | null>(null);
  const [activeChapterTab, setActiveChapterTab] = useState<ChapterTab>('MODULES');

  // Inline "+" in Content Tree
  const [addingSubjForClass, setAddingSubjForClass] = useState<string | null>(null);
  const [inlineSubjName, setInlineSubjName] = useState('');
  const [addingChapForSubj, setAddingChapForSubj] = useState<number | null>(null);
  const [inlineChapName, setInlineChapName] = useState('');
  const [renamingChapId, setRenamingChapId] = useState<string | number | null>(null);
  const [renameChapValue, setRenameChapValue] = useState('');
  const [renameChapBusy, setRenameChapBusy] = useState(false);

  // Chapter Items State
  const [modulesList, setModulesList] = useState<ModuleOrNoteItem[]>([]);
  const [notesList, setNotesList] = useState<ModuleOrNoteItem[]>([]);
  const [lecturesList, setLecturesList] = useState<LectureItem[]>([]);
  const [dppsList, setDppsList] = useState<DPPItem[]>([]);
  const [isLoadingChapterItems, setIsLoadingChapterItems] = useState(false);

  // Add/Edit Modals + Reusable LocationPickerModal
  const [pickerOpenFor, setPickerOpenFor] = useState<ChapterTab | null>(null);
  const [changingFormLoc, setChangingFormLoc] = useState(false);
  const [pendingLoc, setPendingLoc] = useState<LocationPickerResult | null>(null);

  // Reuse from another course modal (LINK / COPY)
  const [reuseKind, setReuseKind] = useState<ChapterTab | null>(null);
  const [reuseCandidates, setReuseCandidates] = useState<
    Array<{
      id: string;
      kind: string;
      title: string;
      source_course_id: string | null;
      source_course_title: string;
      class_name: string;
      subject_name: string;
      chapter_name: string;
      asset_filename?: string;
      video_title?: string;
      questions_count?: number;
    }>
  >([]);
  const [reuseSearch, setReuseSearch] = useState('');
  const [debouncedReuseSearch, setDebouncedReuseSearch] = useState('');
  const [reuseSourceCourse, setReuseSourceCourse] = useState('');
  const [reuseTotalCount, setReuseTotalCount] = useState(0);
  const [reuseHasMore, setReuseHasMore] = useState(false);
  const [isLoadingReuse, setIsLoadingReuse] = useState(false);
  const [isLoadingMoreReuse, setIsLoadingMoreReuse] = useState(false);
  const [reuseMode, setReuseMode] = useState<'LINK' | 'COPY'>('LINK');
  const [isReusing, setIsReusing] = useState(false);
  const reuseReqIdRef = useRef(0);

  // PDF Item Form Modal (Modules & Short Notes)
  const [pdfModalKind, setPdfModalKind] = useState<'MODULES' | 'SHORT_NOTES' | null>(null);
  const [editingPdfItem, setEditingPdfItem] = useState<ModuleOrNoteItem | null>(null);
  const [pdfForm, setPdfForm] = useState({
    title: '',
    description: '',
    order: 1,
    is_free_preview: false,
    is_published: true,
    pdf_asset: null as string | null,
    pdf_asset_details: null as AssetDetails | null,
  });

  // Lecture Form Modal
  const [isLectureModalOpen, setIsLectureModalOpen] = useState(false);
  const [editingLecture, setEditingLecture] = useState<LectureItem | null>(null);
  const [lectureForm, setLectureForm] = useState({
    title: '',
    lecture_number: 1,
    description: '',
    is_published: true,
    videoMode: 'YOUTUBE' as 'YOUTUBE' | 'UPLOAD',
    youtubeUrl: '',
  });
  const [pendingVideoFile, setPendingVideoFile] = useState<File | null>(null);
  const { uploadState: videoUploadState, startUpload: startVideoUpload, resetUpload } = useVideoUpload({
    onError: (err) => showFeedback('error', err.message),
  });

  // DPP Form Modal
  const [isDppModalOpen, setIsDppModalOpen] = useState(false);
  const [editingDpp, setEditingDpp] = useState<DPPItem | null>(null);
  const [dppForm, setDppForm] = useState({
    title: '',
    dpp_number: 1,
    duration_minutes: 30,
    description: '',
    is_published: true,
    question_ids: [] as string[],
  });

  // Secure Document Preview Modal
  const [previewDocItem, setPreviewDocItem] = useState<ModuleOrNoteItem | null>(null);

  // Delete Confirmation
  const [deleteCourseTarget, setDeleteCourseTarget] = useState<CourseItem | null>(null);
  const [isDeletingCourse, setIsDeletingCourse] = useState(false);
  const [isSavingItem, setIsSavingItem] = useState(false);
  const [lectureModalError, setLectureModalError] = useState<string | null>(null);
  const [pdfModalError, setPdfModalError] = useState<string | null>(null);
  const [dppModalError, setDppModalError] = useState<string | null>(null);

  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  const showFeedback = (type: 'success' | 'error', message: string) => {
    setFeedback({ type, message });
    setTimeout(() => setFeedback(null), 5000);
  };

  const fetchCoursesAndOptions = useCallback(async () => {
    setIsLoadingCourses(true);
    try {
      const [cRes, optRes] = await Promise.all([
        apiClient.get<CourseItem[]>('/admin-panel/courses/?page_size=100'),
        apiClient.get<{
          classes?: AcademicClassOption[];
          exams?: ExamOption[];
        }>('/admin-panel/options/'),
      ]);
      const courseList = asList<CourseItem>(cRes);
      setCourses(courseList);
      setClassOptions(optRes.classes || []);
      setExamOptions(optRes.exams || []);

      try {
        const catRes = await apiClient.get<CategoryOption[]>('/admin-panel/course-categories/');
        setCategoryOptions(asList<CategoryOption>(catRes));
      } catch {
        setCategoryOptions([]);
      }

      if (initialCourseId) {
        const matched = courseList.find((c) => c.id === initialCourseId);
        if (matched) {
          setSelectedCourse(matched);
        }
      }
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to load courses.');
    } finally {
      setIsLoadingCourses(false);
    }
  }, [initialCourseId]);

  useEffect(() => {
    fetchCoursesAndOptions();
  }, [fetchCoursesAndOptions]);

  // Sync overview form when course changes
  useEffect(() => {
    if (!selectedCourse) return;
    setOverviewForm({
      title: selectedCourse.title || '',
      subtitle: selectedCourse.subtitle || '',
      description: selectedCourse.description || '',
      price: String(selectedCourse.price ?? '0'),
      original_price: selectedCourse.original_price ? String(selectedCourse.original_price) : '',
      exam: selectedCourse.exam || '',
      category: selectedCourse.category || '',
      thumbnail_url: selectedCourse.thumbnail_url || '',
      is_published: !!selectedCourse.is_published,
      allow_self_enrollment: selectedCourse.allow_self_enrollment ?? true,
      classes: selectedCourse.classes || [],
    });
    apiClient
      .get<{ results?: CourseFeatureItem[] } | CourseFeatureItem[]>(
        `/admin-panel/course-features/?course=${selectedCourse.id}`
      )
      .then((res) => setCourseFeatures(asList<CourseFeatureItem>(res)))
      .catch(() => setCourseFeatures([]));
    apiClient
      .get<{ results?: CourseAddonItem[] } | CourseAddonItem[]>(
        `/admin-panel/course-addons/?course=${selectedCourse.id}`
      )
      .then((res) => setCourseAddons(asList<CourseAddonItem>(res)))
      .catch(() => setCourseAddons([]));
  }, [selectedCourse]);

  const handleRenameChapter = async (chapterId: string | number, currentName: string) => {
    const trimmed = renameChapValue.trim();
    if (!trimmed) {
      showFeedback('error', 'Chapter name cannot be empty.');
      return;
    }
    if (trimmed === currentName) {
      setRenamingChapId(null);
      return;
    }
    setRenameChapBusy(true);
    try {
      const updated = await apiClient.patch<{ id: string | number; name: string }>(
        `/admin-panel/chapters/${chapterId}/`,
        { name: trimmed },
      );
      const newName = updated?.name || trimmed;
      if (selectedLoc?.chapterId === chapterId) {
        setSelectedLoc({ ...selectedLoc, chapterName: newName });
      }
      setRenamingChapId(null);
      if (selectedCourse) await loadCourseTree(selectedCourse.id);
      showFeedback('success', `Renamed chapter to "${newName}".`);
    } catch (err) {
      showFeedback(
        'error',
        err instanceof ApiError ? err.message : 'Could not rename chapter. A chapter with this name may already exist in this subject.',
      );
    } finally {
      setRenameChapBusy(false);
    }
  };

  const loadCourseTree = useCallback(async (cId: string) => {
    setIsLoadingTree(true);
    try {
      const res = await apiClient.get<CourseTreeResponse>(`/admin-panel/courses/${cId}/tree/`);
      const classes = res.classes || [];
      setCourseTree(classes);
      setExpandedClasses((prev) => {
        const next = { ...prev };
        classes.forEach((cls) => {
          if (next[cls.id] === undefined) next[cls.id] = true;
        });
        return next;
      });
      setExpandedSubjects((prev) => {
        const next = { ...prev };
        classes.forEach((cls) =>
          cls.subjects.forEach((subj) => {
            if (next[subj.id] === undefined) next[subj.id] = true;
          })
        );
        return next;
      });
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to load course tree.');
    } finally {
      setIsLoadingTree(false);
    }
  }, []);

  useEffect(() => {
    if (selectedCourse && workspaceTab === 'content') {
      loadCourseTree(selectedCourse.id);
    }
  }, [selectedCourse, workspaceTab, loadCourseTree]);

  const loadChapterContent = useCallback(async (courseId: string, chapterId: string) => {
    setIsLoadingChapterItems(true);
    try {
      const [modRes, notesRes, lecRes, dppRes] = await Promise.all([
        fetchAllPages<ModuleOrNoteItem>(
          `/course-content/admin/items/?course=${courseId}&chapter=${chapterId}&section_type=MODULES`
        ),
        fetchAllPages<ModuleOrNoteItem>(
          `/course-content/admin/items/?course=${courseId}&chapter=${chapterId}&section_type=SHORT_NOTES`
        ),
        fetchAllPages<LectureItem>(`/admin-panel/lectures/?course=${courseId}&chapter=${chapterId}&page_size=500`),
        fetchAllPages<DPPItem>(`/admin-panel/dpps/?course=${courseId}&chapter=${chapterId}&page_size=500`),
      ]);
      setModulesList(modRes);
      setNotesList(notesRes);
      setLecturesList(lecRes);
      setDppsList(dppRes);
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to load chapter content.');
    } finally {
      setIsLoadingChapterItems(false);
    }
  }, []);

  useEffect(() => {
    if (selectedCourse && selectedLoc?.chapterId) {
      loadChapterContent(selectedCourse.id, selectedLoc.chapterId);
    }
  }, [selectedCourse, selectedLoc?.chapterId, loadChapterContent]);

  const loadQuestionsForDpp = useCallback(async (chapterId: string) => {
    try {
      const [chapQ, allQ] = await Promise.all([
        apiClient.get<QuestionSummary[]>(`/admin-panel/questions/?chapter=${chapterId}&page_size=50`),
        apiClient.get<QuestionSummary[]>(`/admin-panel/questions/?page_size=50`),
      ]);
      const combined = [...asList<QuestionSummary>(chapQ), ...asList<QuestionSummary>(allQ)];
      const unique = Array.from(new Map(combined.map((q) => [q.id, q])).values());
      setAllQuestions(unique);
    } catch {
      setAllQuestions([]);
    }
  }, []);

  // Save Overview
  const handleSaveOverview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCourse) return;
    if (overviewForm.classes.length === 0) {
      showFeedback('error', 'Select at least one eligible academic class for this course.');
      return;
    }
    setIsSavingOverview(true);
    try {
      const updated = await apiClient.patch<CourseItem>(`/admin-panel/courses/${selectedCourse.id}/`, {
        title: overviewForm.title.trim(),
        subtitle: overviewForm.subtitle.trim(),
        description: overviewForm.description.trim(),
        price: Number(overviewForm.price || 0),
        original_price: overviewForm.original_price ? Number(overviewForm.original_price) : null,
        exam: overviewForm.exam || null,
        category: overviewForm.category || null,
        thumbnail_url: overviewForm.thumbnail_url || '',
        is_published: overviewForm.is_published,
        allow_self_enrollment: overviewForm.allow_self_enrollment,
        classes: overviewForm.classes,
      });
      await Promise.all([
        apiClient.post(`/admin-panel/courses/${selectedCourse.id}/sync-features/`, {
          features: courseFeatures
            .filter((f) => f.text.trim())
            .map((f, idx) => ({ ...(f.id ? { id: f.id } : {}), text: f.text.trim(), order: idx + 1 })),
        }),
        apiClient.post(`/admin-panel/courses/${selectedCourse.id}/sync-addons/`, {
          addons: courseAddons
            .filter((a) => a.title.trim())
            .map((a, idx) => ({
              ...(a.id ? { id: a.id } : {}),
              title: a.title.trim(),
              description: (a.description || '').trim(),
              price: Number(a.price || 0),
              addon_type: a.addon_type || 'MODULE',
              order: idx + 1,
            })),
        }),
      ]);
      setSelectedCourse(updated);
      setCourses((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      showFeedback('success', 'Course overview, modules, add-ons, and eligible classes saved.');
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to save course.');
    } finally {
      setIsSavingOverview(false);
    }
  };

  const handleTogglePublishCourse = async (c: CourseItem) => {
    try {
      const updated = await apiClient.patch<CourseItem>(`/admin-panel/courses/${c.id}/`, {
        is_published: !c.is_published,
      });
      setCourses((prev) => prev.map((row) => (row.id === updated.id ? updated : row)));
      if (selectedCourse?.id === updated.id) setSelectedCourse(updated);
      showFeedback('success', `Course ${updated.is_published ? 'published' : 'moved to draft'}.`);
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Could not toggle publish status.');
    }
  };

  const handleCreateCourse = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCourseForm.title.trim()) return;
    if (newCourseForm.classes.length === 0) {
      showFeedback('error', 'Select at least one eligible academic class.');
      return;
    }
    setIsSavingOverview(true);
    try {
      const created = await apiClient.post<CourseItem>('/admin-panel/courses/', {
        title: newCourseForm.title.trim(),
        price: Number(newCourseForm.price || 0),
        classes: newCourseForm.classes,
        is_published: newCourseForm.is_published,
        allow_self_enrollment: true,
      });
      setCourses((prev) => [created, ...prev]);
      setIsNewCourseModalOpen(false);
      setNewCourseForm({ title: '', price: '0', classes: [], is_published: false });
      setSelectedCourse(created);
      setWorkspaceTab('overview');
      showFeedback('success', `Created course "${created.title}".`);
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to create course.');
    } finally {
      setIsSavingOverview(false);
    }
  };

  const handleDeleteCourse = async () => {
    if (!deleteCourseTarget) return;
    setIsDeletingCourse(true);
    try {
      await apiClient.delete(`/admin-panel/courses/${deleteCourseTarget.id}/`);
      setCourses((prev) => prev.filter((c) => c.id !== deleteCourseTarget.id));
      if (selectedCourse?.id === deleteCourseTarget.id) setSelectedCourse(null);
      setDeleteCourseTarget(null);
      showFeedback('success', 'Course deleted.');
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Could not delete course.');
    } finally {
      setIsDeletingCourse(false);
    }
  };

  // Inline + Subject / Chapter inside Content Tree
  const handleInlineAddSubject = async (classId: string) => {
    if (!selectedCourse || !inlineSubjName.trim()) return;
    try {
      await apiClient.post(`/admin-panel/courses/${selectedCourse.id}/add-subject/`, {
        academic_class: classId,
        name: inlineSubjName.trim(),
      });
      setAddingSubjForClass(null);
      setInlineSubjName('');
      await loadCourseTree(selectedCourse.id);
      showFeedback('success', 'Subject added to course.');
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to add subject.');
    }
  };

  const handleInlineAddChapter = async (cls: CourseTreeClass, subjId: number, subjName: string) => {
    if (!selectedCourse || !inlineChapName.trim()) return;
    try {
      const ch = await apiClient.post<{ id: string; name: string }>(
        `/admin-panel/courses/${selectedCourse.id}/add-chapter/`,
        { subject: subjId, name: inlineChapName.trim() }
      );
      setAddingChapForSubj(null);
      setInlineChapName('');
      await loadCourseTree(selectedCourse.id);
      if (ch?.id) {
        setSelectedLoc({
          courseId: selectedCourse.id,
          courseTitle: selectedCourse.title,
          classId: cls.id,
          className: cls.name,
          subjectId: subjId,
          subjectName: subjName,
          chapterId: ch.id,
          chapterName: ch.name,
        });
      }
      showFeedback('success', 'Chapter added to course.');
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to add chapter.');
    }
  };

  // Debounce reuse modal search input (300ms)
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedReuseSearch(reuseSearch.trim());
    }, 300);
    return () => clearTimeout(timer);
  }, [reuseSearch]);

  const fetchReuseLibrary = useCallback(
    async (
      courseId: string,
      kind: ChapterTab,
      q: string,
      sourceCourseId: string,
      offset: number,
      append: boolean
    ) => {
      const reqId = ++reuseReqIdRef.current;
      if (append) {
        setIsLoadingMoreReuse(true);
      } else {
        setIsLoadingReuse(true);
      }
      try {
        const params = new URLSearchParams({
          kind,
          limit: '40',
          offset: String(offset),
        });
        if (q) params.set('q', q);
        if (sourceCourseId) params.set('source_course', sourceCourseId);
        const res = await apiClient.get<{
          count: number;
          has_more: boolean;
          results: typeof reuseCandidates;
        }>(`/admin-panel/courses/${courseId}/reusable-library/?${params.toString()}`);

        if (reqId !== reuseReqIdRef.current) return;
        const rows = Array.isArray(res?.results) ? res.results : [];
        setReuseTotalCount(typeof res?.count === 'number' ? res.count : rows.length);
        setReuseHasMore(Boolean(res?.has_more));
        setReuseCandidates((prev) => (append ? [...prev, ...rows] : rows));
      } catch (err) {
        if (reqId !== reuseReqIdRef.current) return;
        showFeedback('error', err instanceof ApiError ? err.message : 'Failed to load reusable items.');
        if (!append) {
          setReuseCandidates([]);
          setReuseTotalCount(0);
          setReuseHasMore(false);
        }
      } finally {
        if (reqId === reuseReqIdRef.current) {
          setIsLoadingReuse(false);
          setIsLoadingMoreReuse(false);
        }
      }
    },
    []
  );

  useEffect(() => {
    if (!reuseKind || !selectedCourse) return;
    fetchReuseLibrary(selectedCourse.id, reuseKind, debouncedReuseSearch, reuseSourceCourse, 0, false);
  }, [reuseKind, selectedCourse, debouncedReuseSearch, reuseSourceCourse, fetchReuseLibrary]);

  // Open Reuse Modal
  const handleOpenReuse = (kind: ChapterTab) => {
    if (!selectedCourse || !selectedLoc) return;
    reuseReqIdRef.current += 1;
    setReuseCandidates([]);
    setReuseTotalCount(0);
    setReuseHasMore(false);
    setReuseSearch('');
    setDebouncedReuseSearch('');
    setReuseSourceCourse('');
    setReuseKind(kind);
  };

  const handleCloseReuse = () => {
    reuseReqIdRef.current += 1;
    setReuseKind(null);
  };

  const handleReuseContent = async (sourceId: string) => {
    if (!selectedCourse || !selectedLoc || !reuseKind) return;
    setIsReusing(true);
    try {
      await apiClient.post(`/admin-panel/courses/${selectedCourse.id}/reuse-content/`, {
        kind: reuseKind,
        source_id: sourceId,
        target_chapter_id: selectedLoc.chapterId,
        mode: reuseMode,
      });
      await loadChapterContent(selectedCourse.id, selectedLoc.chapterId);
      handleCloseReuse();
      showFeedback('success', `Content ${reuseMode === 'LINK' ? 'linked' : 'copied'} into ${selectedLoc.chapterName}.`);
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to reuse content.');
    } finally {
      setIsReusing(false);
    }
  };

  const handleTriggerAdd = (kind: ChapterTab) => {
    setPickerOpenFor(kind);
    setChangingFormLoc(false);
  };

  const openFormWithLocation = (kind: ChapterTab, loc: LocationPickerResult) => {
    setSelectedLoc(loc);
    setPendingLoc(loc);
    setActiveChapterTab(kind);

    if (kind === 'MODULES' || kind === 'SHORT_NOTES') {
      setEditingPdfItem(null);
      setPdfModalError(null);
      setPdfForm({
        title: '',
        description: '',
        order: (kind === 'MODULES' ? modulesList.length : notesList.length) + 1,
        is_free_preview: false,
        is_published: true,
        pdf_asset: null,
        pdf_asset_details: null,
      });
      setPdfModalKind(kind);
    } else if (kind === 'LECTURES') {
      setEditingLecture(null);
      setLectureModalError(null);
      resetUpload();
      setPendingVideoFile(null);
      setLectureForm({
        title: '',
        lecture_number: lecturesList.length + 1,
        description: '',
        is_published: true,
        videoMode: 'YOUTUBE',
        youtubeUrl: '',
      });
      setIsLectureModalOpen(true);
    } else if (kind === 'DPP') {
      setEditingDpp(null);
      setDppModalError(null);
      setDppForm({
        title: `${loc.chapterName} DPP ${dppsList.length + 1}`,
        dpp_number: dppsList.length + 1,
        duration_minutes: 30,
        description: '',
        is_published: true,
        question_ids: [],
      });
      loadQuestionsForDpp(loc.chapterId);
      setIsDppModalOpen(true);
    }
  };

  // Save Module / Short Note
  const handleSavePdfItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSavingItem) return;
    setPdfModalError(null);
    if (!selectedCourse || !pendingLoc || !pdfModalKind) {
      setPdfModalError('Please choose the location (click Change above) before saving.');
      return;
    }
    if (!pdfForm.title.trim()) {
      setPdfModalError('Title is required.');
      return;
    }
    setIsSavingItem(true);
    try {
      const payload = {
        course: selectedCourse.id,
        section_type: pdfModalKind,
        subject: pendingLoc.subjectId,
        chapter: pendingLoc.chapterId,
        title: pdfForm.title.trim(),
        description: pdfForm.description.trim(),
        order: Number(pdfForm.order || 1),
        is_free_preview: pdfForm.is_free_preview,
        is_published: pdfForm.is_published,
        pdf_asset: pdfForm.pdf_asset,
        viewer_mode: 'STRONG',
      };
      if (editingPdfItem) {
        await apiClient.patch(`/course-content/admin/items/${editingPdfItem.id}/`, payload);
      } else {
        await apiClient.post('/course-content/admin/items/', payload);
      }
      setPdfModalKind(null);
      await Promise.all([
        loadChapterContent(selectedCourse.id, pendingLoc.chapterId),
        loadCourseTree(selectedCourse.id),
      ]);
      showFeedback('success', `${pdfModalKind === 'MODULES' ? 'Module' : 'Short Note'} saved.`);
    } catch (err) {
      setPdfModalError(err instanceof ApiError ? err.message : 'Failed to save PDF item.');
    } finally {
      setIsSavingItem(false);
    }
  };

  const handleDeletePdfItem = async (itemId: string) => {
    if (!selectedCourse || !selectedLoc) return;
    try {
      await apiClient.delete(`/course-content/admin/items/${itemId}/`);
      await Promise.all([
        loadChapterContent(selectedCourse.id, selectedLoc.chapterId),
        loadCourseTree(selectedCourse.id),
      ]);
      showFeedback('success', 'Item deleted.');
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Could not delete item.');
    }
  };

  const closeLectureModal = () => {
    resetUpload();
    setLectureModalError(null);
    setIsLectureModalOpen(false);
  };

  // Save Lecture
  const handleSaveLecture = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSavingItem) return;
    setLectureModalError(null);

    if (!selectedCourse || !pendingLoc) {
      setLectureModalError('Please choose the location (click Change above) before saving.');
      return;
    }
    const validation = validateLectureSubmission({
      hasCourse: true,
      hasLocation: true,
      title: lectureForm.title,
      videoMode: lectureForm.videoMode,
      youtubeUrl: lectureForm.youtubeUrl,
    });
    if (validation.error) {
      setLectureModalError(validation.error);
      return;
    }

    const safeLectureNumber = getSafeLectureNumber(lectureForm.lecture_number, lecturesList.length);

    setIsSavingItem(true);
    let newlyCreatedVideoId: string | null = null;
    try {
      let videoId: string | null = editingLecture?.video?.id || null;
      if (lectureForm.videoMode === 'YOUTUBE' && lectureForm.youtubeUrl.trim() && validation.youtubeId) {
        const createdVid = await apiClient.post<{ id: string }>('/admin-panel/videos/', {
          title: lectureForm.title.trim(),
          video_source_type: 'YOUTUBE',
          youtube_video_id: validation.youtubeId,
          status: 'READY',
          is_published: true,
        });
        videoId = createdVid.id;
        newlyCreatedVideoId = createdVid.id;
      }

      const lecturePayload = {
        course: selectedCourse.id,
        chapter: pendingLoc.chapterId,
        lecture_number: safeLectureNumber,
        title: lectureForm.title.trim(),
        description: lectureForm.description.trim(),
        is_published: lectureForm.is_published,
        ...(videoId ? { video_id: videoId } : {}),
      };

      const savedLecture = editingLecture
        ? await apiClient.patch<LectureItem>(`/admin-panel/lectures/${editingLecture.id}/`, lecturePayload)
        : await apiClient.post<LectureItem>('/admin-panel/lectures/', lecturePayload);

      // Lecture saved successfully, so video is no longer an orphan
      newlyCreatedVideoId = null;

      let uploadWarning: string | undefined;
      if (lectureForm.videoMode === 'UPLOAD' && pendingVideoFile && savedLecture?.id) {
        const uploadRes = await startVideoUpload(pendingVideoFile, lectureForm.title.trim(), savedLecture.id);
        if (!uploadRes) {
          setEditingLecture(savedLecture);
          setLectureModalError('Video upload failed or was cancelled. Lecture metadata was saved; retry upload or cancel.');
          return;
        }
        uploadWarning = uploadRes.warning;
      }

      setLectureModalError(null);
      setIsLectureModalOpen(false);
      await Promise.all([
        loadChapterContent(selectedCourse.id, pendingLoc.chapterId),
        loadCourseTree(selectedCourse.id),
      ]);
      showFeedback('success', uploadWarning || 'Lecture saved.');
    } catch (err) {
      if (newlyCreatedVideoId) {
        apiClient.delete(`/admin-panel/videos/${newlyCreatedVideoId}/`).catch(() => {});
      }
      setLectureModalError(err instanceof ApiError ? err.message : 'Failed to save lecture.');
    } finally {
      setIsSavingItem(false);
    }
  };

  const handleDeleteLecture = async (lectureId: string) => {
    if (!selectedCourse || !selectedLoc) return;
    try {
      await apiClient.delete(`/admin-panel/lectures/${lectureId}/`);
      await Promise.all([
        loadChapterContent(selectedCourse.id, selectedLoc.chapterId),
        loadCourseTree(selectedCourse.id),
      ]);
      showFeedback('success', 'Lecture deleted.');
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Could not delete lecture.');
    }
  };

  // Save DPP (Interactive Question-by-Question, NO PDF)
  const handleSaveDpp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSavingItem) return;
    setDppModalError(null);
    if (!selectedCourse || !pendingLoc) {
      setDppModalError('Please choose the location (click Change above) before saving.');
      return;
    }
    if (!dppForm.title.trim()) {
      setDppModalError('DPP title is required.');
      return;
    }
    setIsSavingItem(true);
    try {
      const payload = {
        course: selectedCourse.id,
        chapter: pendingLoc.chapterId,
        dpp_number: Number(dppForm.dpp_number || 1),
        title: dppForm.title.trim(),
        description: dppForm.description.trim(),
        duration_minutes: Number(dppForm.duration_minutes || 30),
        is_published: dppForm.is_published,
        question_ids: dppForm.question_ids,
      };
      if (editingDpp) {
        await apiClient.patch(`/admin-panel/dpps/${editingDpp.id}/`, payload);
      } else {
        await apiClient.post('/admin-panel/dpps/', payload);
      }
      setIsDppModalOpen(false);
      await Promise.all([
        loadChapterContent(selectedCourse.id, pendingLoc.chapterId),
        loadCourseTree(selectedCourse.id),
      ]);
      showFeedback('success', 'Interactive DPP saved.');
    } catch (err) {
      setDppModalError(err instanceof ApiError ? err.message : 'Failed to save DPP.');
    } finally {
      setIsSavingItem(false);
    }
  };

  const handleDeleteDpp = async (dppId: string) => {
    if (!selectedCourse || !selectedLoc) return;
    try {
      await apiClient.delete(`/admin-panel/dpps/${dppId}/`);
      await Promise.all([
        loadChapterContent(selectedCourse.id, selectedLoc.chapterId),
        loadCourseTree(selectedCourse.id),
      ]);
      showFeedback('success', 'DPP deleted.');
    } catch (err) {
      showFeedback('error', err instanceof ApiError ? err.message : 'Could not delete DPP.');
    }
  };

  const filteredCourses = courses.filter((c) =>
    c.title.toLowerCase().includes(searchQuery.trim().toLowerCase())
  );

  // =========================================================================
  // RENDER: COURSE WORKSPACE VIEW [Overview | Content]
  // =========================================================================
  if (selectedCourse) {
    return (
      <div className="space-y-5 max-w-7xl mx-auto pb-16">
        {feedback && (
          <div
            className={`p-3.5 rounded-xl border text-xs flex items-center gap-2 ${feedback.type === 'success'
                ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
              }`}
          >
            {feedback.type === 'success' ? (
              <CheckCircle className="w-4 h-4 shrink-0" />
            ) : (
              <AlertCircle className="w-4 h-4 shrink-0" />
            )}
            <span>{feedback.message}</span>
          </div>
        )}

        {/* Workspace Top Header */}
        <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-800">
          <div className="flex items-center gap-3">
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setSelectedCourse(null);
                setSelectedLoc(null);
              }}
              className="border-slate-700 text-slate-300 gap-1.5"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Courses
            </Button>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-bold text-slate-100">{selectedCourse.title}</h1>
                <Badge
                  className={
                    selectedCourse.is_published
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                      : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                  }
                >
                  {selectedCourse.is_published ? 'Published' : 'Draft'}
                </Badge>
              </div>
              <p className="text-xs text-slate-400">
                ₹{selectedCourse.price} · {selectedCourse.enrolled_count || 0} enrolled · Classes:{' '}
                {(selectedCourse.classes_names || []).join(', ') || 'None selected'}
              </p>
            </div>
          </div>

          {/* Overview | Content Tabs */}
          <div className="flex items-center gap-1 p-1 rounded-xl bg-slate-900 border border-slate-800">
            <button
              type="button"
              onClick={() => setWorkspaceTab('overview')}
              className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition-all ${workspaceTab === 'overview'
                  ? 'bg-brand-600 text-white shadow-sm'
                  : 'text-slate-400 hover:text-white'
                }`}
            >
              Overview
            </button>
            <button
              type="button"
              onClick={() => setWorkspaceTab('content')}
              className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition-all ${workspaceTab === 'content'
                  ? 'bg-brand-600 text-white shadow-sm'
                  : 'text-slate-400 hover:text-white'
                }`}
            >
              Content
            </button>
            <button
              type="button"
              onClick={() => setWorkspaceTab('chapter-order')}
              className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition-all ${workspaceTab === 'chapter-order'
                  ? 'bg-amber-400 text-slate-950 shadow-sm font-bold'
                  : 'text-slate-400 hover:text-white'
                }`}
            >
              Chapter Order
            </button>
            <button
              type="button"
              onClick={() => setWorkspaceTab('home-courses')}
              className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition-all ${workspaceTab === 'home-courses'
                  ? 'bg-amber-400 text-slate-950 shadow-sm font-bold'
                  : 'text-slate-400 hover:text-white'
                }`}
            >
              Home Page Courses
            </button>
            <button
              type="button"
              onClick={() => setWorkspaceTab('ordering')}
              className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition-all ${workspaceTab === 'ordering'
                  ? 'bg-amber-400 text-slate-950 shadow-sm font-bold'
                  : 'text-slate-400 hover:text-white'
                }`}
            >
              Order &amp; Display
            </button>
          </div>
        </div>

        {workspaceTab === 'chapter-order' && (
          <ChapterOrderPanel
            onSuccess={(msg) => showFeedback('success', msg)}
            onError={(msg) => showFeedback('error', msg)}
          />
        )}

        {workspaceTab === 'home-courses' && (
          <HomePageCoursesPanel
            onSuccess={(msg) => showFeedback('success', msg)}
            onError={(msg) => showFeedback('error', msg)}
          />
        )}

        {workspaceTab === 'ordering' && (
          <OrderAndDisplayPanel
            onSuccess={(msg) => showFeedback('success', msg)}
            onError={(msg) => showFeedback('error', msg)}
          />
        )}

        {/* OVERVIEW TAB */}
        {workspaceTab === 'overview' && (
          <form onSubmit={handleSaveOverview} className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card className="lg:col-span-2 p-6 bg-slate-900 border-slate-800 space-y-5">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="sm:col-span-2">
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">Course Title *</label>
                  <input
                    type="text"
                    required
                    value={overviewForm.title}
                    onChange={(e) => setOverviewForm({ ...overviewForm, title: e.target.value })}
                    className="w-full px-3.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-brand-500"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">Price (INR ₹)</label>
                  <input
                    type="number"
                    min={0}
                    value={overviewForm.price}
                    onChange={(e) => setOverviewForm({ ...overviewForm, price: e.target.value })}
                    className="w-full px-3.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-brand-500"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">Original MRP (optional)</label>
                  <input
                    type="number"
                    min={0}
                    value={overviewForm.original_price}
                    onChange={(e) => setOverviewForm({ ...overviewForm, original_price: e.target.value })}
                    placeholder="e.g. 9999"
                    className="w-full px-3.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-brand-500"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">Exam Tag</label>
                  <select
                    value={overviewForm.exam}
                    onChange={(e) => setOverviewForm({ ...overviewForm, exam: e.target.value })}
                    className="w-full px-3.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-brand-500"
                  >
                    <option value="">All / General</option>
                    {examOptions.map((ex) => (
                      <option key={ex.id} value={ex.id}>
                        {ex.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">Category</label>
                  <select
                    value={overviewForm.category}
                    onChange={(e) => setOverviewForm({ ...overviewForm, category: e.target.value })}
                    className="w-full px-3.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-brand-500"
                  >
                    <option value="">Uncategorized</option>
                    {categoryOptions.map((cat) => (
                      <option key={cat.id} value={cat.id}>
                        {cat.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="sm:col-span-2">
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">Subtitle</label>
                  <input
                    type="text"
                    value={overviewForm.subtitle}
                    onChange={(e) => setOverviewForm({ ...overviewForm, subtitle: e.target.value })}
                    className="w-full px-3.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-brand-500"
                  />
                </div>

                <div className="sm:col-span-2">
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">Description</label>
                  <textarea
                    rows={3}
                    value={overviewForm.description}
                    onChange={(e) => setOverviewForm({ ...overviewForm, description: e.target.value })}
                    className="w-full px-3.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-brand-500"
                  />
                </div>
              </div>

              {/* Eligible Classes Checkboxes */}
              <div className="pt-2 border-t border-slate-800 space-y-2.5">
                <label className="block text-xs font-bold uppercase tracking-wider text-slate-300">
                  Eligible Classes (tick one or more)
                </label>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  {classOptions.map((cls) => {
                    const checked = overviewForm.classes.includes(cls.id);
                    return (
                      <label
                        key={cls.id}
                        className={`px-3 py-2.5 rounded-xl border text-xs font-semibold cursor-pointer flex items-center gap-2 transition-all ${checked
                            ? 'bg-brand-500/15 border-brand-500/50 text-white'
                            : 'bg-slate-950 border-slate-800 text-slate-400 hover:border-slate-700'
                          }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            setOverviewForm((prev) => ({
                              ...prev,
                              classes: e.target.checked
                                ? [...prev.classes, cls.id]
                                : prev.classes.filter((id) => id !== cls.id),
                            }));
                          }}
                          className="rounded border-slate-700 bg-slate-900 text-brand-500"
                        />
                        <span>{cls.name}</span>
                      </label>
                    );
                  })}
                </div>
              </div>

              {/* Included Curriculum Modules & Optional Add-ons */}
              <div className="pt-4 border-t border-slate-800 space-y-3">
                <div className="flex items-center justify-between">
                  <div>
                    <label className="block text-xs font-bold uppercase tracking-wider text-slate-300">
                      Included Modules &amp; Optional Add-ons
                    </label>
                    <p className="text-[11px] text-slate-500">
                      Shown on homepage course showcase cards (e.g. Curriculum Modules, Recommended Add-ons)
                    </p>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      setCourseAddons((prev) => [
                        ...prev,
                        { title: '', description: '', price: 0, addon_type: 'MODULE' },
                      ])
                    }
                    className="h-7 px-2.5 text-[11px] border-slate-700 text-slate-200 gap-1"
                  >
                    <Plus className="w-3 h-3" /> Add Item
                  </Button>
                </div>
                {courseAddons.length === 0 ? (
                  <p className="text-xs text-slate-500 italic">No modules or add-ons added yet.</p>
                ) : (
                  <div className="space-y-2">
                    {courseAddons.map((addon, idx) => (
                      <div
                        key={addon.id || `addon-${idx}`}
                        className="p-3 rounded-xl bg-slate-950 border border-slate-800 grid grid-cols-1 sm:grid-cols-12 gap-2 items-center"
                      >
                        <input
                          type="text"
                          placeholder="Title (e.g. Board Pre-Board Test Series)"
                          value={addon.title}
                          onChange={(e) =>
                            setCourseAddons((prev) =>
                              prev.map((a, i) => (i === idx ? { ...a, title: e.target.value } : a))
                            )
                          }
                          className="sm:col-span-5 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                        />
                        <select
                          value={addon.addon_type}
                          onChange={(e) =>
                            setCourseAddons((prev) =>
                              prev.map((a, i) =>
                                i === idx
                                  ? { ...a, addon_type: e.target.value as CourseAddonItem['addon_type'] }
                                  : a
                              )
                            )
                          }
                          className="sm:col-span-3 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                        >
                          <option value="MODULE">Included Module</option>
                          <option value="ADDON">Optional Add-on</option>
                          <option value="TEST_SERIES">Test Series</option>
                          <option value="BOOK">Book</option>
                        </select>
                        <input
                          type="number"
                          min={0}
                          placeholder="₹ Price"
                          value={addon.price}
                          onChange={(e) =>
                            setCourseAddons((prev) =>
                              prev.map((a, i) => (i === idx ? { ...a, price: e.target.value } : a))
                            )
                          }
                          className="sm:col-span-3 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                        />
                        <button
                          type="button"
                          onClick={() => setCourseAddons((prev) => prev.filter((_, i) => i !== idx))}
                          className="sm:col-span-1 p-1.5 text-rose-400 hover:text-rose-300 justify-self-end"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Course Highlights / Features */}
              <div className="pt-4 border-t border-slate-800 space-y-3">
                <div className="flex items-center justify-between">
                  <label className="block text-xs font-bold uppercase tracking-wider text-slate-300">
                    Pedagogical Highlights &amp; Inclusions
                  </label>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => setCourseFeatures((prev) => [...prev, { text: '' }])}
                    className="h-7 px-2.5 text-[11px] border-slate-700 text-slate-200 gap-1"
                  >
                    <Plus className="w-3 h-3" /> Add Highlight
                  </Button>
                </div>
                {courseFeatures.length === 0 ? (
                  <p className="text-xs text-slate-500 italic">No highlights added yet.</p>
                ) : (
                  <div className="space-y-2">
                    {courseFeatures.map((feat, idx) => (
                      <div key={feat.id || `feat-${idx}`} className="flex items-center gap-2">
                        <input
                          type="text"
                          placeholder="e.g. Complete CBSE Class 10 syllabus with marking scheme"
                          value={feat.text}
                          onChange={(e) =>
                            setCourseFeatures((prev) =>
                              prev.map((f, i) => (i === idx ? { ...f, text: e.target.value } : f))
                            )
                          }
                          className="flex-1 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-white"
                        />
                        <button
                          type="button"
                          onClick={() => setCourseFeatures((prev) => prev.filter((_, i) => i !== idx))}
                          className="p-1.5 text-rose-400 hover:text-rose-300"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="pt-2 flex justify-end">
                <Button
                  type="submit"
                  disabled={isSavingOverview || isUploadingCover}
                  className="bg-brand-600 hover:bg-brand-500 text-white gap-2"
                >
                  {isSavingOverview ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
                  Save Overview
                </Button>
              </div>
            </Card>

            {/* Right Sidebar Settings & Cover */}
            <div className="space-y-4">
              <Card className="p-5 bg-slate-900 border-slate-800 space-y-4">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">Visibility & Enrollment</h3>
                <label className="flex items-center justify-between gap-3 p-3 rounded-xl bg-slate-950 border border-slate-800 cursor-pointer">
                  <div>
                    <p className="text-xs font-bold text-slate-100">Publish Course</p>
                    <p className="text-[11px] text-slate-400">Visible to students in catalog</p>
                  </div>
                  <input
                    type="checkbox"
                    checked={overviewForm.is_published}
                    onChange={(e) => setOverviewForm({ ...overviewForm, is_published: e.target.checked })}
                    className="w-4 h-4 rounded border-slate-700 bg-slate-900 text-brand-500"
                  />
                </label>

                <label className="flex items-center justify-between gap-3 p-3 rounded-xl bg-slate-950 border border-slate-800 cursor-pointer">
                  <div>
                    <p className="text-xs font-bold text-slate-100">Allow Self Enrollment</p>
                    <p className="text-[11px] text-slate-400">Free courses allow 1-tap join</p>
                  </div>
                  <input
                    type="checkbox"
                    checked={overviewForm.allow_self_enrollment}
                    onChange={(e) =>
                      setOverviewForm({ ...overviewForm, allow_self_enrollment: e.target.checked })
                    }
                    className="w-4 h-4 rounded border-slate-700 bg-slate-900 text-brand-500"
                  />
                </label>
              </Card>

              <Card className="p-5 bg-slate-900 border-slate-800">
                <CourseImageUploader
                  value={overviewForm.thumbnail_url}
                  onChange={(url) => setOverviewForm((prev) => ({ ...prev, thumbnail_url: url }))}
                  onUploadingChange={setIsUploadingCover}
                />
              </Card>
            </div>
          </form>
        )}

        {/* CONTENT TAB */}
        {workspaceTab === 'content' && (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Left: ONLY THIS COURSE's Class > Subject > Chapter Tree */}
            <Card className="lg:col-span-4 p-4 bg-slate-900 border-slate-800 space-y-3 h-fit">
              <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
                <div>
                  <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">Course Syllabus Tree</h2>
                  <p className="text-[11px] text-slate-500">Only classes, subjects &amp; chapters in this course</p>
                </div>
              </div>

              {isLoadingTree ? (
                <div className="py-10 flex justify-center text-slate-400">
                  <Loader2 className="w-5 h-5 animate-spin" />
                </div>
              ) : courseTree.length === 0 ? (
                <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 text-center space-y-2">
                  <p className="text-xs text-slate-300">No eligible classes ticked on this course.</p>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setWorkspaceTab('overview')}
                    className="border-slate-700 text-xs"
                  >
                    Go to Overview &amp; Tick Classes
                  </Button>
                </div>
              ) : (
                <div className="space-y-2">
                  {courseTree.map((cls) => {
                    const clsOpen = !!expandedClasses[cls.id];
                    return (
                      <div key={cls.id} className="rounded-xl border border-slate-800 bg-slate-950/60 overflow-hidden">
                        <div className="px-3 py-2 flex items-center justify-between gap-2 bg-slate-950">
                          <button
                            type="button"
                            onClick={() => setExpandedClasses((p) => ({ ...p, [cls.id]: !p[cls.id] }))}
                            className="flex items-center gap-1.5 text-xs font-bold text-slate-100 flex-1 text-left"
                          >
                            {clsOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                            <Layers className="w-3.5 h-3.5 text-brand-400" />
                            <span>{cls.name}</span>
                          </button>
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => {
                                setExpandedClasses((p) => ({ ...p, [cls.id]: true }));
                                setAddingSubjForClass(addingSubjForClass === cls.id ? null : cls.id);
                                setInlineSubjName('');
                              }}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-semibold bg-brand-500/15 text-brand-300 hover:bg-brand-500/25 border border-brand-500/30"
                            >
                              <Plus className="w-3 h-3" /> Subject
                            </button>
                            <button
                              type="button"
                              title={`Delete ${cls.name}`}
                              onClick={async () => {
                                if (!window.confirm(`Delete class "${cls.name}" and its nested subjects/chapters?`)) return;
                                try {
                                  await apiClient.delete(`/admin-panel/classes/${cls.id}/?confirm=true`);
                                  await loadCourseTree(selectedCourse.id);
                                  showFeedback('success', `Deleted class "${cls.name}".`);
                                } catch (err) {
                                  showFeedback('error', err instanceof ApiError ? err.message : 'Could not delete class.');
                                }
                              }}
                              className="p-1 rounded text-slate-400 hover:text-rose-400 hover:bg-slate-800"
                            >
                              <Trash2 className="w-3 h-3" />
                            </button>
                          </div>
                        </div>

                        {clsOpen && (
                          <div className="p-2 space-y-2">
                            {addingSubjForClass === cls.id && (
                              <div className="flex items-center gap-1.5 p-1.5 rounded-lg bg-slate-900 border border-brand-500/30">
                                <input
                                  type="text"
                                  value={inlineSubjName}
                                  onChange={(e) => setInlineSubjName(e.target.value)}
                                  placeholder="Subject name (e.g. Physics)"
                                  className="flex-1 bg-slate-950 border border-slate-800 rounded px-2 py-1 text-xs text-white focus:outline-none"
                                  onKeyDown={(e) => {
                                    if (e.key === 'Enter') {
                                      e.preventDefault();
                                      handleInlineAddSubject(cls.id);
                                    }
                                  }}
                                />
                                <Button
                                  size="sm"
                                  onClick={() => handleInlineAddSubject(cls.id)}
                                  className="h-6 px-2 text-[11px] bg-brand-600"
                                >
                                  Add
                                </Button>
                              </div>
                            )}

                            {cls.subjects.map((subj) => {
                              const subjOpen = !!expandedSubjects[subj.id];
                              return (
                                <div
                                  key={subj.id}
                                  className="rounded-lg border border-slate-800/80 bg-slate-900/40 overflow-hidden"
                                >
                                  <div className="px-2.5 py-1.5 flex items-center justify-between gap-2">
                                    <button
                                      type="button"
                                      onClick={() =>
                                        setExpandedSubjects((p) => ({ ...p, [subj.id]: !p[subj.id] }))
                                      }
                                      className="flex items-center gap-1.5 text-xs font-semibold text-slate-200 flex-1 text-left"
                                    >
                                      {subjOpen ? (
                                        <ChevronDown className="w-3.5 h-3.5" />
                                      ) : (
                                        <ChevronRight className="w-3.5 h-3.5" />
                                      )}
                                      <BookOpen className="w-3.5 h-3.5 text-emerald-400" />
                                      <span>{subj.name}</span>
                                    </button>
                                    <div className="flex items-center gap-1">
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setExpandedSubjects((p) => ({ ...p, [subj.id]: true }));
                                          setAddingChapForSubj(addingChapForSubj === subj.id ? null : subj.id);
                                          setInlineChapName('');
                                        }}
                                        className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/25"
                                      >
                                        <Plus className="w-3 h-3" /> Chapter
                                      </button>
                                      <button
                                        type="button"
                                        title={`Delete ${subj.name}`}
                                        onClick={async () => {
                                          if (!window.confirm(`Delete subject "${subj.name}" and its nested chapters?`)) return;
                                          try {
                                            await apiClient.delete(`/admin-panel/subjects/${subj.id}/?confirm=true`);
                                            await loadCourseTree(selectedCourse.id);
                                            showFeedback('success', `Deleted subject "${subj.name}".`);
                                          } catch (err) {
                                            showFeedback('error', err instanceof ApiError ? err.message : 'Could not delete subject.');
                                          }
                                        }}
                                        className="p-1 rounded text-slate-400 hover:text-rose-400 hover:bg-slate-800"
                                      >
                                        <Trash2 className="w-3 h-3" />
                                      </button>
                                    </div>
                                  </div>

                                  {subjOpen && (
                                    <div className="px-2 pb-2 space-y-1">
                                      {addingChapForSubj === subj.id && (
                                        <div className="flex items-center gap-1.5 p-1.5 rounded bg-slate-950 border border-emerald-500/30">
                                          <input
                                            type="text"
                                            value={inlineChapName}
                                            onChange={(e) => setInlineChapName(e.target.value)}
                                            placeholder="Chapter name"
                                            className="flex-1 bg-slate-900 border border-slate-800 rounded px-2 py-1 text-xs text-white focus:outline-none"
                                            onKeyDown={(e) => {
                                              if (e.key === 'Enter') {
                                                e.preventDefault();
                                                handleInlineAddChapter(cls, subj.id, subj.name);
                                              }
                                            }}
                                          />
                                          <Button
                                            size="sm"
                                            onClick={() => handleInlineAddChapter(cls, subj.id, subj.name)}
                                            className="h-6 px-2 text-[11px] bg-emerald-600"
                                          >
                                            Add
                                          </Button>
                                        </div>
                                      )}

                                      {subj.chapters.map((ch) => {
                                        const isActive = selectedLoc?.chapterId === ch.id;
                                        if (renamingChapId === ch.id) {
                                          return (
                                            <div key={ch.id} className="flex items-center gap-1 p-1 rounded bg-slate-950 border border-indigo-500/40">
                                              <input
                                                type="text"
                                                autoFocus
                                                value={renameChapValue}
                                                disabled={renameChapBusy}
                                                onChange={(e) => setRenameChapValue(e.target.value)}
                                                onKeyDown={(e) => {
                                                  if (e.key === 'Enter') {
                                                    e.preventDefault();
                                                    handleRenameChapter(ch.id, ch.name);
                                                  } else if (e.key === 'Escape') {
                                                    setRenamingChapId(null);
                                                  }
                                                }}
                                                className="flex-1 min-w-0 bg-slate-900 border border-slate-800 rounded px-2 py-1 text-xs text-white focus:outline-none focus:border-indigo-500"
                                              />
                                              <button
                                                type="button"
                                                title="Save name"
                                                disabled={renameChapBusy}
                                                onClick={() => handleRenameChapter(ch.id, ch.name)}
                                                className="p-1.5 rounded text-emerald-400 hover:bg-slate-800 shrink-0 disabled:opacity-50"
                                              >
                                                {renameChapBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Check className="w-3 h-3" />}
                                              </button>
                                              <button
                                                type="button"
                                                title="Cancel"
                                                disabled={renameChapBusy}
                                                onClick={() => setRenamingChapId(null)}
                                                className="p-1.5 rounded text-slate-400 hover:bg-slate-800 shrink-0 disabled:opacity-50"
                                              >
                                                <X className="w-3 h-3" />
                                              </button>
                                            </div>
                                          );
                                        }
                                        return (
                                          <div key={ch.id} className="flex items-center gap-1">
                                            <button
                                              type="button"
                                              onClick={() =>
                                                setSelectedLoc({
                                                  courseId: selectedCourse.id,
                                                  courseTitle: selectedCourse.title,
                                                  classId: cls.id,
                                                  className: cls.name,
                                                  subjectId: subj.id,
                                                  subjectName: subj.name,
                                                  chapterId: ch.id,
                                                  chapterName: ch.name,
                                                })
                                              }
                                              className={`flex-1 min-w-0 px-2.5 py-2 rounded-lg text-left text-xs flex items-center justify-between gap-2 transition-all ${isActive
                                                  ? 'bg-brand-500/20 border border-brand-500/50 text-white font-semibold'
                                                  : 'bg-slate-950/60 border border-slate-800/60 text-slate-300 hover:text-white'
                                                }`}
                                            >
                                              <span className="truncate">{ch.name}</span>
                                              {ch.counts && (
                                                <span className="text-[10px] text-slate-400 shrink-0 font-mono">
                                                  {ch.counts.modules +
                                                    ch.counts.lectures +
                                                    ch.counts.dpps +
                                                    ch.counts.short_notes}
                                                </span>
                                              )}
                                            </button>
                                            <button
                                              type="button"
                                              title={`Rename ${ch.name}`}
                                              onClick={() => {
                                                setRenamingChapId(ch.id);
                                                setRenameChapValue(ch.name);
                                              }}
                                              className="p-1.5 rounded text-slate-400 hover:text-indigo-300 hover:bg-slate-800 shrink-0"
                                            >
                                              <Edit2 className="w-3 h-3" />
                                            </button>
                                            <button
                                              type="button"
                                              title={`Delete ${ch.name}`}
                                              onClick={async () => {
                                                if (!window.confirm(`Delete chapter "${ch.name}" and its linked items?`)) return;
                                                try {
                                                  await apiClient.delete(`/admin-panel/chapters/${ch.id}/?confirm=true`);
                                                  if (selectedLoc?.chapterId === ch.id) setSelectedLoc(null);
                                                  await loadCourseTree(selectedCourse.id);
                                                  showFeedback('success', `Deleted chapter "${ch.name}".`);
                                                } catch (err) {
                                                  showFeedback('error', err instanceof ApiError ? err.message : 'Could not delete chapter.');
                                                }
                                              }}
                                              className="p-1.5 rounded text-slate-400 hover:text-rose-400 hover:bg-slate-800 shrink-0"
                                            >
                                              <Trash2 className="w-3 h-3" />
                                            </button>
                                          </div>
                                        );
                                      })}
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </Card>

            {/* Right: 4 Chapter Content Tabs (Modules | Lectures | DPP | Short Notes) */}
            <Card className="lg:col-span-8 p-5 bg-slate-900 border-slate-800 space-y-4">
              {!selectedLoc ? (
                <div className="py-16 text-center space-y-3">
                  <BookOpen className="w-10 h-10 text-slate-600 mx-auto" />
                  <h3 className="text-sm font-bold text-slate-200">Select a Chapter or Add Content</h3>
                  <p className="text-xs text-slate-400 max-w-md mx-auto">
                    Pick any chapter on the left tree, or launch an Add button below using the Location Picker modal.
                  </p>
                  <div className="flex flex-wrap justify-center gap-2 pt-2">
                    <Button size="sm" onClick={() => handleTriggerAdd('MODULES')} className="bg-brand-600 gap-1.5">
                      <Plus className="w-3.5 h-3.5" /> Module
                    </Button>
                    <Button size="sm" onClick={() => handleTriggerAdd('LECTURES')} className="bg-indigo-600 gap-1.5">
                      <Plus className="w-3.5 h-3.5" /> Lecture
                    </Button>
                    <Button size="sm" onClick={() => handleTriggerAdd('DPP')} className="bg-emerald-600 gap-1.5">
                      <Plus className="w-3.5 h-3.5" /> DPP
                    </Button>
                    <Button size="sm" onClick={() => handleTriggerAdd('SHORT_NOTES')} className="bg-amber-600 gap-1.5">
                      <Plus className="w-3.5 h-3.5" /> Short Note
                    </Button>
                  </div>
                </div>
              ) : (
                <>
                  {/* Chapter Breadcrumb & Tabs */}
                  <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-800">
                    <div>
                      <p className="text-[11px] text-brand-400 font-semibold">
                        {selectedLoc.className} &gt; {selectedLoc.subjectName}
                      </p>
                      <h2 className="text-lg font-bold text-white">{selectedLoc.chapterName}</h2>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleOpenReuse(activeChapterTab)}
                        className="border-slate-700 text-slate-200 hover:bg-slate-800 gap-1.5"
                      >
                        <Layers className="w-3.5 h-3.5" />
                        Reuse from another course
                      </Button>
                      <Button
                        size="sm"
                        onClick={() => handleTriggerAdd(activeChapterTab)}
                        className="bg-brand-600 hover:bg-brand-500 text-white gap-1.5"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        {activeChapterTab === 'MODULES'
                          ? 'Add Module (PDF)'
                          : activeChapterTab === 'LECTURES'
                            ? 'Add Lecture'
                            : activeChapterTab === 'DPP'
                              ? 'Add DPP'
                              : 'Add Short Note (PDF)'}
                      </Button>
                    </div>
                  </div>

                  {/* Four Content Tabs */}
                  <div className="flex flex-wrap gap-1.5 p-1 rounded-xl bg-slate-950 border border-slate-800">
                    {(
                      [
                        { id: 'MODULES', label: `Modules (${modulesList.length})`, icon: FileText },
                        { id: 'LECTURES', label: `Lectures (${lecturesList.length})`, icon: Video },
                        { id: 'DPP', label: `DPP (${dppsList.length})`, icon: HelpCircle },
                        { id: 'SHORT_NOTES', label: `Short Notes (${notesList.length})`, icon: BookOpen },
                      ] as const
                    ).map((tab) => {
                      const Icon = tab.icon;
                      return (
                        <button
                          key={tab.id}
                          type="button"
                          onClick={() => setActiveChapterTab(tab.id)}
                          className={`flex-1 min-w-[120px] px-3 py-2 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-all ${activeChapterTab === tab.id
                              ? 'bg-brand-600 text-white shadow'
                              : 'text-slate-400 hover:text-white'
                            }`}
                        >
                          <Icon className="w-3.5 h-3.5" />
                          <span>{tab.label}</span>
                        </button>
                      );
                    })}
                  </div>

                  {isLoadingChapterItems ? (
                    <div className="py-12 flex justify-center text-slate-400">
                      <Loader2 className="w-5 h-5 animate-spin" />
                    </div>
                  ) : (
                    <div className="space-y-2.5">
                      {/* MODULES / SHORT NOTES LIST */}
                      {(activeChapterTab === 'MODULES' || activeChapterTab === 'SHORT_NOTES') &&
                        (() => {
                          const list = activeChapterTab === 'MODULES' ? modulesList : notesList;
                          if (list.length === 0) {
                            return (
                              <p className="text-xs text-slate-400 py-8 text-center">
                                No {activeChapterTab === 'MODULES' ? 'Modules' : 'Short Notes'} added yet.
                              </p>
                            );
                          }
                          return list.map((item) => (
                            <div
                              key={item.id}
                              className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-3"
                            >
                              <div className="min-w-0">
                                <div className="flex items-center gap-2">
                                  <FileText className="w-4 h-4 text-brand-400 shrink-0" />
                                  <span className="text-sm font-semibold text-slate-100 truncate">{item.title}</span>
                                  {item.is_free_preview && (
                                    <Badge className="bg-emerald-500/15 text-emerald-300 border-emerald-500/30 text-[10px]">
                                      Free Preview
                                    </Badge>
                                  )}
                                  {!item.is_published && (
                                    <Badge className="bg-amber-500/15 text-amber-300 border-amber-500/30 text-[10px]">
                                      Draft
                                    </Badge>
                                  )}
                                </div>
                                <p className="text-[11px] text-slate-500 mt-0.5 truncate">
                                  {item.pdf_asset_details
                                    ? `Protected PDF: ${item.pdf_asset_details.original_filename}`
                                    : 'No PDF attached'}
                                </p>
                              </div>
                              <div className="flex items-center gap-1.5 shrink-0">
                                {item.pdf_asset_details && (
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() => setPreviewDocItem(item)}
                                    className="h-8 text-xs border-slate-700 text-slate-200 gap-1"
                                  >
                                    <Eye className="w-3.5 h-3.5" /> View
                                  </Button>
                                )}
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => {
                                    setPendingLoc(selectedLoc);
                                    setPdfModalError(null);
                                    setEditingPdfItem(item);
                                    setPdfForm({
                                      title: item.title,
                                      description: item.description || '',
                                      order: item.order || 1,
                                      is_free_preview: item.is_free_preview,
                                      is_published: item.is_published,
                                      pdf_asset: item.pdf_asset || null,
                                      pdf_asset_details: item.pdf_asset_details || null,
                                    });
                                    setPdfModalKind(activeChapterTab);
                                  }}
                                  className="h-8 w-8 p-0 text-slate-400 hover:text-white"
                                >
                                  <Edit2 className="w-3.5 h-3.5" />
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => handleDeletePdfItem(item.id)}
                                  className="h-8 w-8 p-0 text-rose-400 hover:text-rose-300"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </Button>
                              </div>
                            </div>
                          ));
                        })()}

                      {/* LECTURES LIST */}
                      {activeChapterTab === 'LECTURES' &&
                        (lecturesList.length === 0 ? (
                          <p className="text-xs text-slate-400 py-8 text-center">No lectures added yet.</p>
                        ) : (
                          lecturesList.map((lec) => (
                            <div
                              key={lec.id}
                              className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-3"
                            >
                              <div className="min-w-0">
                                <div className="flex items-center gap-2">
                                  <Video className="w-4 h-4 text-indigo-400 shrink-0" />
                                  <span className="text-sm font-semibold text-slate-100 truncate">
                                    #{lec.lecture_number} · {lec.title}
                                  </span>
                                  {lec.video?.used_in_courses_label && (
                                    <Badge variant="outline" className="text-[10px] border-slate-700 text-slate-300">
                                      {lec.video.used_in_courses_label}
                                    </Badge>
                                  )}
                                  {lec.video?.status && lec.video.video_source_type === 'CLOUD' && (
                                    <Badge
                                      title={
                                        lec.video.error_message ||
                                        (lec.video.status === 'FAILED' ? 'Processing failed' : undefined)
                                      }
                                      className={`text-[10px] border ${
                                        lec.video.status === 'READY'
                                          ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                                          : lec.video.status === 'FAILED'
                                            ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                                            : lec.video.status === 'PROCESSING'
                                              ? 'bg-blue-500/15 text-blue-300 border-blue-500/30'
                                              : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                                      }`}
                                    >
                                      {lec.video.status === 'UPLOADED'
                                        ? 'Uploaded'
                                        : lec.video.status === 'QUEUED'
                                          ? 'Queued'
                                          : lec.video.status === 'PROCESSING'
                                            ? `Processing ${lec.video.processing_progress ?? 0}%`
                                            : lec.video.status === 'READY'
                                              ? 'Ready'
                                              : 'Failed'}
                                    </Badge>
                                  )}
                                  {lec.video?.video_source_type === 'CLOUD' &&
                                    (lec.video.status === 'FAILED' ||
                                      lec.video.status === 'QUEUED' ||
                                      lec.video.status === 'UPLOADED') && (
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="outline"
                                      onClick={async () => {
                                        try {
                                          await apiClient.post(`/content/videos/${lec.video!.id}/reprocess/`, {});
                                          showFeedback('success', 'Video re-queued for processing.');
                                          if (selectedCourse && selectedLoc) {
                                            await loadChapterContent(selectedCourse.id, selectedLoc.chapterId);
                                          }
                                        } catch (err) {
                                          showFeedback(
                                            'error',
                                            err instanceof ApiError ? err.message : 'Failed to retry processing.'
                                          );
                                        }
                                      }}
                                      className={`h-5 px-2 text-[10px] ${
                                        lec.video.status === 'FAILED'
                                          ? 'border-rose-500/40 text-rose-300 hover:bg-rose-500/10'
                                          : 'border-amber-500/40 text-amber-300 hover:bg-amber-500/10'
                                      }`}
                                    >
                                      Reprocess
                                    </Button>
                                  )}
                                  {lec.video?.error_message && lec.video.status !== 'READY' && (
                                    <span className="text-[10px] text-amber-300 truncate max-w-xs" title={lec.video.error_message}>
                                      {lec.video.error_message}
                                    </span>
                                  )}
                                </div>
                                <p className="text-[11px] text-slate-500 mt-0.5 truncate">
                                  {lec.video
                                    ? `${lec.video.video_source_type}: ${lec.video.title}`
                                    : 'No video linked yet'}
                                </p>
                              </div>
                              <div className="flex items-center gap-1 shrink-0">
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => {
                                    setPendingLoc(selectedLoc);
                                    setLectureModalError(null);
                                    setEditingLecture(lec);
                                    setPendingVideoFile(null);
                                    resetUpload();
                                    setLectureForm({
                                      title: lec.title,
                                      lecture_number: lec.lecture_number,
                                      description: lec.description || '',
                                      is_published: lec.is_published,
                                      videoMode:
                                        lec.video?.video_source_type === 'CLOUD' ? 'UPLOAD' : 'YOUTUBE',
                                      youtubeUrl: lec.video?.youtube_video_id || '',
                                    });
                                    setIsLectureModalOpen(true);
                                  }}
                                  className="h-8 w-8 p-0 text-slate-400 hover:text-white"
                                >
                                  <Edit2 className="w-3.5 h-3.5" />
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => handleDeleteLecture(lec.id)}
                                  className="h-8 w-8 p-0 text-rose-400 hover:text-rose-300"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </Button>
                              </div>
                            </div>
                          ))
                        ))}

                      {/* DPP LIST (Question by question, never PDF) */}
                      {activeChapterTab === 'DPP' &&
                        (dppsList.length === 0 ? (
                          <p className="text-xs text-slate-400 py-8 text-center">
                            No interactive DPPs added yet.
                          </p>
                        ) : (
                          dppsList.map((dpp) => (
                            <div
                              key={dpp.id}
                              className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-3"
                            >
                              <div className="min-w-0">
                                <div className="flex items-center gap-2">
                                  <HelpCircle className="w-4 h-4 text-emerald-400 shrink-0" />
                                  <span className="text-sm font-semibold text-slate-100 truncate">
                                    DPP #{dpp.dpp_number} · {dpp.title}
                                  </span>
                                  <Badge className="bg-emerald-500/10 text-emerald-300 border-emerald-500/30 text-[10px]">
                                    {dpp.questions_count} Qs · Interactive
                                  </Badge>
                                </div>
                                <p className="text-[11px] text-slate-500 mt-0.5">
                                  {dpp.duration_minutes} mins · {dpp.is_published ? 'Published' : 'Draft'}
                                </p>
                              </div>
                              <div className="flex items-center gap-1 shrink-0">
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => {
                                    setPendingLoc(selectedLoc);
                                    setDppModalError(null);
                                    setEditingDpp(dpp);
                                    loadQuestionsForDpp(selectedLoc.chapterId);
                                    setDppForm({
                                      title: dpp.title,
                                      dpp_number: dpp.dpp_number,
                                      duration_minutes: dpp.duration_minutes,
                                      description: dpp.description || '',
                                      is_published: dpp.is_published,
                                      question_ids: (dpp.dpp_questions || []).map((dq) => dq.question),
                                    });
                                    setIsDppModalOpen(true);
                                  }}
                                  className="h-8 w-8 p-0 text-slate-400 hover:text-white"
                                >
                                  <Edit2 className="w-3.5 h-3.5" />
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => handleDeleteDpp(dpp.id)}
                                  className="h-8 w-8 p-0 text-rose-400 hover:text-rose-300"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </Button>
                              </div>
                            </div>
                          ))
                        ))}
                    </div>
                  )}
                </>
              )}
            </Card>
          </div>
        )}

        {/* REUSABLE LOCATION PICKER MODAL */}
        <LocationPickerModal
          isOpen={!!pickerOpenFor || changingFormLoc}
          onClose={() => {
            setPickerOpenFor(null);
            setChangingFormLoc(false);
          }}
          courseId={selectedCourse.id}
          courseTitle={selectedCourse.title}
          initialClassId={selectedLoc?.classId}
          initialSubjectId={selectedLoc?.subjectId}
          initialChapterId={selectedLoc?.chapterId}
          title={
            changingFormLoc
              ? 'Change Target Location'
              : `Select Location for ${pickerOpenFor === 'MODULES'
                ? 'Module'
                : pickerOpenFor === 'LECTURES'
                  ? 'Lecture'
                  : pickerOpenFor === 'DPP'
                    ? 'Interactive DPP'
                    : 'Short Note'
              }`
          }
          onSelect={(loc) => {
            if (changingFormLoc) {
              setPendingLoc(loc);
              setChangingFormLoc(false);
            } else if (pickerOpenFor) {
              openFormWithLocation(pickerOpenFor, loc);
              setPickerOpenFor(null);
            }
          }}
        />

        {/* MODULE / SHORT NOTE ADD/EDIT MODAL */}
        {pdfModalKind && (
          <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
            <Card className="w-full max-w-lg bg-slate-900 border-slate-800 p-6 space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-base font-bold text-white">
                  {editingPdfItem ? 'Edit' : 'Add'} {pdfModalKind === 'MODULES' ? 'Module' : 'Short Note'} (View-Only PDF)
                </h3>
                <button type="button" onClick={() => setPdfModalKind(null)} className="text-slate-400 hover:text-white">
                  <X className="w-4 h-4" />
                </button>
              </div>

              {pendingLoc && (
                <div className="p-2.5 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-2 text-xs">
                  <span className="text-slate-300 truncate flex items-center gap-1.5">
                    <MapPin className="w-3.5 h-3.5 text-brand-400 shrink-0" />
                    {pendingLoc.className} &gt; {pendingLoc.subjectName} &gt; {pendingLoc.chapterName}
                  </span>
                  <button
                    type="button"
                    onClick={() => setChangingFormLoc(true)}
                    className="text-brand-400 hover:underline font-semibold shrink-0"
                  >
                    Change
                  </button>
                </div>
              )}

              <form onSubmit={handleSavePdfItem} noValidate className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1">Title *</label>
                  <input
                    type="text"
                    required
                    value={pdfForm.title}
                    onChange={(e) => setPdfForm({ ...pdfForm, title: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white"
                  />
                </div>

                <FileUploader
                  kind="PDF"
                  label="Protected PDF File (Watermarked, View-Only)"
                  currentAsset={pdfForm.pdf_asset_details}
                  onSuccess={(asset) =>
                    setPdfForm((prev) => ({ ...prev, pdf_asset: asset.id, pdf_asset_details: asset }))
                  }
                  onClear={() => setPdfForm((prev) => ({ ...prev, pdf_asset: null, pdf_asset_details: null }))}
                />

                <div className="flex items-center gap-6">
                  <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={pdfForm.is_free_preview}
                      onChange={(e) => setPdfForm({ ...pdfForm, is_free_preview: e.target.checked })}
                    />
                    Free Preview
                  </label>
                  <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={pdfForm.is_published}
                      onChange={(e) => setPdfForm({ ...pdfForm, is_published: e.target.checked })}
                    />
                    Published
                  </label>
                </div>

                {pdfModalError && (
                  <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-start gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" />
                    <span>{pdfModalError}</span>
                  </div>
                )}

                <div className="flex justify-end gap-2 pt-2">
                  <Button type="button" variant="outline" onClick={() => setPdfModalKind(null)} className="border-slate-700">
                    Cancel
                  </Button>
                  <Button type="submit" disabled={isSavingItem} className="bg-brand-600 hover:bg-brand-500 text-white">
                    {isSavingItem ? 'Saving...' : 'Save'}
                  </Button>
                </div>
              </form>
            </Card>
          </div>
        )}

        {/* LECTURE ADD/EDIT MODAL */}
        {isLectureModalOpen && (
          <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
            <Card className="w-full max-w-lg bg-slate-900 border-slate-800 p-6 space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-base font-bold text-white">{editingLecture ? 'Edit Lecture' : 'Add Lecture'}</h3>
                <button
                  type="button"
                  onClick={closeLectureModal}
                  className="text-slate-400 hover:text-white"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              {pendingLoc && (
                <div className="p-2.5 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-2 text-xs">
                  <span className="text-slate-300 truncate flex items-center gap-1.5">
                    <MapPin className="w-3.5 h-3.5 text-brand-400 shrink-0" />
                    {pendingLoc.className} &gt; {pendingLoc.subjectName} &gt; {pendingLoc.chapterName}
                  </span>
                  <button
                    type="button"
                    onClick={() => setChangingFormLoc(true)}
                    className="text-brand-400 hover:underline font-semibold shrink-0"
                  >
                    Change
                  </button>
                </div>
              )}

              <form onSubmit={handleSaveLecture} noValidate className="space-y-3.5">
                <div className="grid grid-cols-4 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-300 mb-1">#</label>
                    <input
                      type="number"
                      value={lectureForm.lecture_number || ''}
                      onChange={(e) => {
                        const val = parseInt(e.target.value, 10);
                        setLectureForm({ ...lectureForm, lecture_number: Number.isNaN(val) ? 0 : val });
                      }}
                      className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white"
                    />
                  </div>
                  <div className="col-span-3">
                    <label className="block text-xs font-semibold text-slate-300 mb-1">Lecture Title *</label>
                    <input
                      type="text"
                      required
                      value={lectureForm.title}
                      onChange={(e) => setLectureForm({ ...lectureForm, title: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white"
                    />
                  </div>
                </div>

                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setLectureForm({ ...lectureForm, videoMode: 'YOUTUBE' })}
                    className={`flex-1 py-2 rounded-xl text-xs font-semibold border ${lectureForm.videoMode === 'YOUTUBE'
                        ? 'bg-brand-500/20 border-brand-500 text-white'
                        : 'bg-slate-950 border-slate-800 text-slate-400'
                      }`}
                  >
                    YouTube URL / ID
                  </button>
                  <button
                    type="button"
                    onClick={() => setLectureForm({ ...lectureForm, videoMode: 'UPLOAD' })}
                    className={`flex-1 py-2 rounded-xl text-xs font-semibold border ${lectureForm.videoMode === 'UPLOAD'
                        ? 'bg-brand-500/20 border-brand-500 text-white'
                        : 'bg-slate-950 border-slate-800 text-slate-400'
                      }`}
                  >
                    Upload Video to R2
                  </button>
                </div>

                {lectureForm.videoMode === 'YOUTUBE' ? (
                  <div>
                    <label className="block text-xs font-semibold text-slate-300 mb-1">YouTube Video URL or ID</label>
                    <input
                      type="text"
                      maxLength={500}
                      value={lectureForm.youtubeUrl}
                      onChange={(e) => setLectureForm({ ...lectureForm, youtubeUrl: e.target.value })}
                      placeholder="https://www.youtube.com/watch?v=... (up to 500 chars)"
                      className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white"
                    />
                  </div>
                ) : (
                  <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
                    <label className="block text-xs font-semibold text-slate-300">Select Video File (MP4/WebM)</label>
                    <input
                      type="file"
                      accept="video/*"
                      onChange={(e) => setPendingVideoFile(e.target.files?.[0] || null)}
                      className="text-xs text-slate-300 w-full"
                    />
                    {videoUploadState.isUploading && (
                      <div className="text-xs text-brand-300 flex items-center gap-2">
                        <Upload className="w-3.5 h-3.5 animate-pulse" />
                        <span>Uploading... {videoUploadState.progressPercent}%</span>
                      </div>
                    )}
                    {videoUploadState.error && (
                      <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-start gap-2">
                        <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" />
                        <span>{videoUploadState.error}</span>
                      </div>
                    )}
                  </div>
                )}

                {lectureModalError && (
                  <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-start gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" />
                    <span>{lectureModalError}</span>
                  </div>
                )}

                <div className="flex justify-end gap-2 pt-2">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={closeLectureModal}
                    className="border-slate-700"
                  >
                    Cancel
                  </Button>
                  <Button
                    type="submit"
                    disabled={isSavingItem || (videoUploadState.isUploading && !videoUploadState.error)}
                    className="bg-brand-600 hover:bg-brand-500 text-white"
                  >
                    {isSavingItem ? 'Saving...' : 'Save Lecture'}
                  </Button>
                </div>
              </form>
            </Card>
          </div>
        )}

        {/* INTERACTIVE DPP ADD/EDIT MODAL */}
        {isDppModalOpen && (
          <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
            <Card className="w-full max-w-2xl bg-slate-900 border-slate-800 p-6 space-y-4 max-h-[90vh] overflow-y-auto">
              <div className="flex items-center justify-between">
                <h3 className="text-base font-bold text-white">
                  {editingDpp ? 'Edit Interactive DPP' : 'Create Interactive DPP (Question-by-Question)'}
                </h3>
                <button type="button" onClick={() => setIsDppModalOpen(false)} className="text-slate-400 hover:text-white">
                  <X className="w-4 h-4" />
                </button>
              </div>

              {pendingLoc && (
                <div className="p-2.5 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-2 text-xs">
                  <span className="text-slate-300 truncate flex items-center gap-1.5">
                    <MapPin className="w-3.5 h-3.5 text-brand-400 shrink-0" />
                    {pendingLoc.className} &gt; {pendingLoc.subjectName} &gt; {pendingLoc.chapterName}
                  </span>
                  <button
                    type="button"
                    onClick={() => setChangingFormLoc(true)}
                    className="text-brand-400 hover:underline font-semibold shrink-0"
                  >
                    Change
                  </button>
                </div>
              )}

              <form onSubmit={handleSaveDpp} noValidate className="space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div className="sm:col-span-2">
                    <label className="block text-xs font-semibold text-slate-300 mb-1">DPP Title *</label>
                    <input
                      type="text"
                      required
                      value={dppForm.title}
                      onChange={(e) => setDppForm({ ...dppForm, title: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-300 mb-1">Duration (mins)</label>
                    <input
                      type="number"
                      min={5}
                      value={dppForm.duration_minutes}
                      onChange={(e) => setDppForm({ ...dppForm, duration_minutes: Number(e.target.value) })}
                      className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                    Attach Questions ({dppForm.question_ids.length} selected · interactive only, no PDF)
                  </label>
                  <div className="max-h-56 overflow-y-auto border border-slate-800 rounded-xl bg-slate-950 divide-y divide-slate-800/70">
                    {allQuestions.map((q) => {
                      const checked = dppForm.question_ids.includes(q.id);
                      return (
                        <label
                          key={q.id}
                          className="flex items-start gap-2.5 p-2.5 text-xs hover:bg-slate-900/60 cursor-pointer"
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(e) => {
                              setDppForm((prev) => ({
                                ...prev,
                                question_ids: e.target.checked
                                  ? [...prev.question_ids, q.id]
                                  : prev.question_ids.filter((id) => id !== q.id),
                              }));
                            }}
                            className="mt-0.5"
                          />
                          <div className="min-w-0 flex-1">
                            <p className="text-slate-200 line-clamp-2">{q.question_text}</p>
                            <p className="text-[10px] text-slate-500 mt-0.5">
                              {q.question_type} · {q.difficulty} {q.chapter_name ? `· ${q.chapter_name}` : ''}
                            </p>
                          </div>
                        </label>
                      );
                    })}
                  </div>
                </div>

                {dppModalError && (
                  <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-start gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" />
                    <span>{dppModalError}</span>
                  </div>
                )}

                <div className="flex justify-end gap-2 pt-2">
                  <Button type="button" variant="outline" onClick={() => setIsDppModalOpen(false)} className="border-slate-700">
                    Cancel
                  </Button>
                  <Button type="submit" disabled={isSavingItem} className="bg-emerald-600 hover:bg-emerald-500 text-white">
                    {isSavingItem ? 'Saving...' : 'Save DPP'}
                  </Button>
                </div>
              </form>
            </Card>
          </div>
        )}

        {/* REUSE FROM ANOTHER COURSE MODAL */}
        {reuseKind && (
          <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
            <Card className="w-full max-w-xl max-h-[85vh] flex flex-col bg-slate-900 border-slate-800 p-6 space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold text-white">Reuse {reuseKind.replace('_', ' ')} from another course</h3>
                  <p className="text-xs text-slate-400">
                    Target: {selectedLoc?.className} &gt; {selectedLoc?.subjectName} &gt; {selectedLoc?.chapterName}
                  </p>
                </div>
                <button type="button" onClick={handleCloseReuse} className="text-slate-400 hover:text-white" aria-label="Close reuse modal">
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="flex items-center gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setReuseMode('LINK')}
                  className={`px-3 py-1.5 rounded-lg border font-semibold ${reuseMode === 'LINK'
                      ? 'bg-brand-500/20 border-brand-500 text-brand-300'
                      : 'bg-slate-950 border-slate-800 text-slate-400'
                    }`}
                >
                  Link (syncs file/video, no duplicate)
                </button>
                <button
                  type="button"
                  onClick={() => setReuseMode('COPY')}
                  className={`px-3 py-1.5 rounded-lg border font-semibold ${reuseMode === 'COPY'
                      ? 'bg-amber-500/20 border-amber-500 text-amber-300'
                      : 'bg-slate-950 border-slate-800 text-slate-400'
                    }`}
                >
                  Copy (independent clone)
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={reuseSearch}
                    onChange={(e) => setReuseSearch(e.target.value)}
                    placeholder="Search title, chapter, subject, course..."
                    className="w-full pl-8 pr-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-brand-500"
                  />
                </div>
                <select
                  value={reuseSourceCourse}
                  onChange={(e) => setReuseSourceCourse(e.target.value)}
                  aria-label="Filter by source course"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-xs text-white focus:outline-none focus:border-brand-500"
                >
                  <option value="">All other courses</option>
                  {courses
                    .filter((c) => c.id !== selectedCourse?.id)
                    .map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.title}
                      </option>
                    ))}
                </select>
              </div>

              <div className="flex items-center justify-between text-[11px] text-slate-400">
                <span>
                  {isLoadingReuse
                    ? 'Searching...'
                    : `Showing ${reuseCandidates.length} of ${reuseTotalCount} item${reuseTotalCount === 1 ? '' : 's'}`}
                </span>
              </div>

              <div className="flex-1 overflow-y-auto space-y-2 pr-1">
                {isLoadingReuse ? (
                  <div className="py-10 flex justify-center">
                    <Loader2 className="w-5 h-5 animate-spin text-brand-400" />
                  </div>
                ) : reuseCandidates.length === 0 ? (
                  <p className="text-xs text-slate-400 py-8 text-center">
                    {debouncedReuseSearch || reuseSourceCourse
                      ? 'No matches found for your search/filter.'
                      : 'No reusable items found in other courses.'}
                  </p>
                ) : (
                  <>
                    {reuseCandidates.map((cand) => {
                      const metaLabel = [
                        cand.source_course_title,
                        cand.class_name,
                        cand.subject_name,
                        cand.chapter_name,
                      ]
                        .filter(Boolean)
                        .join(' · ');
                      const detailMeta =
                        cand.asset_filename ||
                        cand.video_title ||
                        (typeof cand.questions_count === 'number' ? `${cand.questions_count} Qs` : '');
                      return (
                        <div
                          key={cand.id}
                          className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-3"
                        >
                          <div className="min-w-0">
                            <p className="text-xs font-semibold text-white truncate">{cand.title}</p>
                            {metaLabel && (
                              <p className="text-[11px] text-slate-400 truncate">{metaLabel}</p>
                            )}
                            {detailMeta && (
                              <p className="text-[10px] text-slate-500 truncate">{detailMeta}</p>
                            )}
                          </div>
                          <Button
                            size="sm"
                            disabled={isReusing}
                            onClick={() => handleReuseContent(cand.id)}
                            className="bg-brand-600 hover:bg-brand-500 text-white text-xs shrink-0"
                          >
                            {reuseMode === 'LINK' ? 'Link' : 'Copy'}
                          </Button>
                        </div>
                      );
                    })}
                    {reuseHasMore && (
                      <div className="pt-2 flex justify-center">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={isLoadingMoreReuse}
                          onClick={() => {
                            if (selectedCourse && reuseKind) {
                              fetchReuseLibrary(
                                selectedCourse.id,
                                reuseKind,
                                debouncedReuseSearch,
                                reuseSourceCourse,
                                reuseCandidates.length,
                                true
                              );
                            }
                          }}
                          className="border-slate-700 text-slate-200 text-xs"
                        >
                          {isLoadingMoreReuse ? 'Loading...' : 'Load more'}
                        </Button>
                      </div>
                    )}
                  </>
                )}
              </div>
            </Card>
          </div>
        )}

        {/* SECURE PDF PREVIEW MODAL */}
        {previewDocItem && (
          <div className="fixed inset-0 z-[80] bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
            <div className="w-full max-w-5xl">
              <SecureDocumentViewer itemId={previewDocItem.id} onClose={() => setPreviewDocItem(null)} />
            </div>
          </div>
        )}
      </div>
    );
  }

  // =========================================================================
  // RENDER: COURSE LIST VIEW
  // =========================================================================
  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-100 flex items-center gap-2.5">
            <GraduationCap className="w-6 h-6 text-brand-400" /> Courses
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Open any course to manage Overview (eligible classes, pricing, publish) and Content (Modules, Lectures, DPP, Short Notes).
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setShowChapterOrderView((v) => !v);
              setShowHomeCoursesView(false);
              setShowOrderingView(false);
            }}
            className={`border-slate-700 gap-1.5 ${
              showChapterOrderView ? 'bg-amber-400 text-slate-950 border-amber-400 font-bold hover:bg-amber-300' : 'text-slate-200'
            }`}
          >
            <Layers className="w-4 h-4" /> Chapter Order
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setShowHomeCoursesView((v) => !v);
              setShowChapterOrderView(false);
              setShowOrderingView(false);
            }}
            className={`border-slate-700 gap-1.5 ${
              showHomeCoursesView ? 'bg-amber-400 text-slate-950 border-amber-400 font-bold hover:bg-amber-300' : 'text-slate-200'
            }`}
          >
            <Layers className="w-4 h-4" /> Home Page Courses
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setShowOrderingView((v) => !v);
              setShowChapterOrderView(false);
              setShowHomeCoursesView(false);
            }}
            className={`border-slate-700 gap-1.5 ${
              showOrderingView ? 'bg-amber-400 text-slate-950 border-amber-400 font-bold hover:bg-amber-300' : 'text-slate-200'
            }`}
          >
            <Layers className="w-4 h-4" /> Order &amp; Display
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={async () => {
              setIsCategoriesModalOpen(true);
              setEditingCat(null);
              try {
                const res = await apiClient.get<{ results?: CategoryOption[] } | CategoryOption[]>(
                  '/admin-panel/course-categories/'
                );
                setCategoriesFull(asList<CategoryOption>(res));
              } catch {
                setCategoriesFull([]);
              }
            }}
            className="border-slate-700 text-slate-200 gap-1.5"
          >
            <Layers className="w-4 h-4 text-brand-400" /> Homepage Categories
          </Button>
          <Button
            onClick={() => setIsNewCourseModalOpen(true)}
            className="bg-brand-600 hover:bg-brand-500 text-white gap-1.5"
          >
            <Plus className="w-4 h-4" /> Create Course
          </Button>
        </div>
      </div>

      {feedback && (
        <div
          className={`p-3.5 rounded-xl border text-xs flex items-center gap-2 ${feedback.type === 'success'
              ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
              : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
            }`}
        >
          <span>{feedback.message}</span>
        </div>
      )}

      <div className="relative max-w-md">
        <Search className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
        <input
          type="text"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search courses..."
          className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-sm text-white focus:outline-none focus:border-brand-500"
        />
      </div>

      {showChapterOrderView ? (
        <ChapterOrderPanel
          onSuccess={(msg) => showFeedback('success', msg)}
          onError={(msg) => showFeedback('error', msg)}
        />
      ) : showHomeCoursesView ? (
        <HomePageCoursesPanel
          onSuccess={(msg) => showFeedback('success', msg)}
          onError={(msg) => showFeedback('error', msg)}
        />
      ) : showOrderingView ? (
        <OrderAndDisplayPanel
          onSuccess={(msg) => showFeedback('success', msg)}
          onError={(msg) => showFeedback('error', msg)}
        />
      ) : isLoadingCourses ? (
        <div className="py-16 flex justify-center text-slate-400">
          <Loader2 className="w-6 h-6 animate-spin" />
        </div>
      ) : filteredCourses.length === 0 ? (
        <Card className="p-12 text-center bg-slate-900 border-slate-800 text-slate-400 text-sm">
          No courses yet. Click &quot;Create Course&quot; to get started.
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {filteredCourses.map((course) => (
            <Card
              key={course.id}
              className="p-5 bg-slate-900 border-slate-800 hover:border-brand-500/40 transition-all flex flex-col justify-between gap-4"
            >
              <div className="space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedCourse(course);
                      setWorkspaceTab('overview');
                    }}
                    className="text-left text-base font-bold text-white hover:text-brand-400 transition-colors"
                  >
                    {course.title}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleTogglePublishCourse(course)}
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold border shrink-0 flex items-center gap-1 ${course.is_published
                        ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                        : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                      }`}
                  >
                    {course.is_published ? <Unlock className="w-2.5 h-2.5" /> : <Lock className="w-2.5 h-2.5" />}
                    {course.is_published ? 'Published' : 'Draft'}
                  </button>
                </div>

                <div className="flex flex-wrap gap-1.5 text-[11px] text-slate-400">
                  <span className="font-semibold text-slate-200">₹{course.price}</span>
                  <span>·</span>
                  <span>{course.enrolled_count || 0} students</span>
                  {course.exam_name && (
                    <>
                      <span>·</span>
                      <span>{course.exam_name}</span>
                    </>
                  )}
                </div>

                <div className="flex flex-wrap gap-1">
                  {(course.classes_names || []).map((cn) => (
                    <Badge key={cn} variant="outline" className="text-[10px] border-slate-700 text-slate-300">
                      {cn}
                    </Badge>
                  ))}
                </div>
              </div>

              <div className="pt-3 border-t border-slate-800 flex items-center justify-between gap-2">
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    onClick={() => {
                      setSelectedCourse(course);
                      setWorkspaceTab('overview');
                    }}
                    variant="outline"
                    className="h-8 text-xs border-slate-700 text-slate-200"
                  >
                    Overview
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => {
                      setSelectedCourse(course);
                      setWorkspaceTab('content');
                    }}
                    className="h-8 text-xs bg-brand-600 hover:bg-brand-500 text-white"
                  >
                    Content
                  </Button>
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setDeleteCourseTarget(course)}
                  className="h-8 w-8 p-0 text-rose-400 hover:text-rose-300 hover:bg-rose-500/10"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* CREATE COURSE MODAL */}
      {isNewCourseModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <Card className="w-full max-w-md bg-slate-900 border-slate-800 p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-white">Create Course</h3>
              <button
                type="button"
                onClick={() => setIsNewCourseModalOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreateCourse} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-300 mb-1">Course Title *</label>
                <input
                  type="text"
                  required
                  value={newCourseForm.title}
                  onChange={(e) => setNewCourseForm({ ...newCourseForm, title: e.target.value })}
                  placeholder="e.g. JEE Main & Advanced 2027 Batch"
                  className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-300 mb-1">Price (INR ₹)</label>
                <input
                  type="number"
                  min={0}
                  value={newCourseForm.price}
                  onChange={(e) => setNewCourseForm({ ...newCourseForm, price: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-300 mb-1.5">Eligible Classes</label>
                <div className="grid grid-cols-2 gap-2">
                  {classOptions.map((cls) => {
                    const checked = newCourseForm.classes.includes(cls.id);
                    return (
                      <label
                        key={cls.id}
                        className="flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200 cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) =>
                            setNewCourseForm((p) => ({
                              ...p,
                              classes: e.target.checked
                                ? [...p.classes, cls.id]
                                : p.classes.filter((id) => id !== cls.id),
                            }))
                          }
                        />
                        <span>{cls.name}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
              <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={newCourseForm.is_published}
                  onChange={(e) => setNewCourseForm({ ...newCourseForm, is_published: e.target.checked })}
                />
                Publish immediately
              </label>
              <div className="flex justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setIsNewCourseModalOpen(false)}
                  className="border-slate-700"
                >
                  Cancel
                </Button>
                <Button type="submit" disabled={isSavingOverview} className="bg-brand-600 hover:bg-brand-500 text-white">
                  {isSavingOverview ? 'Creating...' : 'Create Course'}
                </Button>
              </div>
            </form>
          </Card>
        </div>
      )}

      <ConfirmDialog
        open={!!deleteCourseTarget}
        onClose={() => setDeleteCourseTarget(null)}
        title="Delete Course"
        description={`Are you sure you want to delete "${deleteCourseTarget?.title}"?`}
        confirmText="Delete"
        variant="danger"
        isLoading={isDeletingCourse}
        onConfirm={handleDeleteCourse}
      />

      {/* HOMEPAGE COURSE CATEGORIES MODAL */}
      {isCategoriesModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <Card className={`w-full ${editingCat ? 'max-w-5xl' : 'max-w-2xl'} max-h-[92vh] overflow-y-auto bg-slate-900 border-slate-800 p-6 space-y-4`}>
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-white">Homepage Course Categories</h3>
                <p className="text-[11px] text-slate-400">
                  Create, edit, or remove homepage category cards with live preview and WhatsApp / Course redirect options
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setEditingCat(null);
                  setIsCategoriesModalOpen(false);
                }}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {editingCat ? (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
                {/* LEFT: CATEGORY EDITOR FORM */}
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    setIsSavingCat(true);
                    try {
                      const payload = {
                        name: editingCat.name.trim(),
                        slug: (editingCat.slug || editingCat.name.toLowerCase().replace(/[^a-z0-9]+/g, '-')).replace(/^-|-$/g, ''),
                        tagline: editingCat.tagline || '',
                        badge: editingCat.badge || '',
                        subtitle: editingCat.subtitle || '',
                        access_label: editingCat.access_label || '',
                        highlight_title: editingCat.highlight_title || '',
                        highlight_price: editingCat.highlight_price || '',
                        image_url: editingCat.image_url || '',
                        cta_label: editingCat.cta_label || '',
                        cta_url: editingCat.cta_url || '',
                        secondary_cta_label: editingCat.secondary_cta_label || '',
                        secondary_cta_url: editingCat.secondary_cta_url || '',
                        order: Number(editingCat.order || 0),
                        is_published: editingCat.is_published ?? true,
                      };
                      let savedCat: CategoryOption;
                      if (editingCat.id) {
                        savedCat = await apiClient.patch<CategoryOption>(`/admin-panel/course-categories/${editingCat.id}/`, payload);
                      } else {
                        savedCat = await apiClient.post<CategoryOption>('/admin-panel/course-categories/', payload);
                      }

                      // Sync category bullet features
                      const cleanedFeatures = catFeaturesDraft
                        .map((f, idx) => ({ id: f.id, text: f.text.trim(), order: idx + 1 }))
                        .filter((f) => f.text.length > 0);
                      const keptIds = new Set(cleanedFeatures.map((f) => f.id).filter((id): id is string => Boolean(id)));
                      const removedIds = catOriginalFeatureIds.filter((id) => !keptIds.has(id));

                      await Promise.all([
                        ...removedIds.map((fid) => apiClient.delete(`/admin-panel/course-features/${fid}/`)),
                        ...cleanedFeatures.map((feat) =>
                          feat.id
                            ? apiClient.patch(`/admin-panel/course-features/${feat.id}/`, {
                                category: savedCat.id,
                                text: feat.text,
                                order: feat.order,
                              })
                            : apiClient.post('/admin-panel/course-features/', {
                                category: savedCat.id,
                                text: feat.text,
                                order: feat.order,
                              })
                        ),
                      ]);

                      const res = await apiClient.get<{ results?: CategoryOption[] } | CategoryOption[]>(
                        '/admin-panel/course-categories/'
                      );
                      const list = asList<CategoryOption>(res);
                      setCategoriesFull(list);
                      setCategoryOptions(list);
                      setEditingCat(null);
                      showFeedback('success', 'Homepage category saved.');
                    } catch (err) {
                      showFeedback('error', err instanceof ApiError ? err.message : 'Failed to save category.');
                    } finally {
                      setIsSavingCat(false);
                    }
                  }}
                  className="space-y-3.5 p-4 rounded-xl bg-slate-950 border border-slate-800"
                >
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-semibold text-slate-300 mb-1">Category Title *</label>
                      <input
                        type="text"
                        required
                        value={editingCat.name}
                        onChange={(e) => setEditingCat({ ...editingCat, name: e.target.value })}
                        placeholder="e.g. Dropper Immersion"
                        className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-300 mb-1">Top Pill Badge</label>
                      <input
                        type="text"
                        value={editingCat.badge || ''}
                        onChange={(e) => setEditingCat({ ...editingCat, badge: e.target.value })}
                        placeholder="e.g. SCHOOL FRIENDLY · FOUNDATION"
                        className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="block text-xs font-semibold text-slate-300 mb-1">Blue Subtitle / Type Label</label>
                      <input
                        type="text"
                        value={editingCat.subtitle || ''}
                        onChange={(e) => setEditingCat({ ...editingCat, subtitle: e.target.value })}
                        placeholder="e.g. FOUNDATION & OLYMPIAD or JEE MAIN & ADVANCED"
                        className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="block text-xs font-semibold text-slate-300 mb-1">Tagline / Description</label>
                      <textarea
                        rows={2}
                        value={editingCat.tagline || ''}
                        onChange={(e) => setEditingCat({ ...editingCat, tagline: e.target.value })}
                        placeholder="Short description shown under the title"
                        className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                      />
                    </div>
                  </div>

                  {/* Bullet Highlights */}
                  <div className="space-y-2 pt-2 border-t border-slate-800/80">
                    <div className="flex items-center justify-between">
                      <label className="text-xs font-semibold text-slate-300">Card Bullet Points</label>
                      <button
                        type="button"
                        onClick={() =>
                          setCatFeaturesDraft((prev) => [
                            ...prev,
                            { text: '', order: prev.length + 1 },
                          ])
                        }
                        className="text-[11px] font-semibold text-amber-400 hover:text-amber-300 flex items-center gap-1"
                      >
                        <Plus className="w-3 h-3" /> Add Bullet
                      </button>
                    </div>
                    {catFeaturesDraft.length === 0 ? (
                      <p className="text-[11px] text-slate-500">No bullet points added yet.</p>
                    ) : (
                      <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
                        {catFeaturesDraft.map((feat, idx) => (
                          <div key={feat.id || `new-${idx}`} className="flex items-center gap-2">
                            <input
                              type="text"
                              value={feat.text}
                              onChange={(e) =>
                                setCatFeaturesDraft((prev) =>
                                  prev.map((item, i) => (i === idx ? { ...item, text: e.target.value } : item))
                                )
                              }
                              placeholder={`Feature ${idx + 1}`}
                              className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                            />
                            <button
                              type="button"
                              onClick={() =>
                                setCatFeaturesDraft((prev) => prev.filter((_, i) => i !== idx))
                              }
                              className="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-500/10"
                              title="Remove bullet"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Redirect / CTA Option */}
                  <div className="space-y-2.5 pt-2 border-t border-slate-800/80">
                    <label className="block text-xs font-semibold text-slate-300">Button Redirect Destination</label>
                    <div className="grid grid-cols-3 gap-1.5">
                      <button
                        type="button"
                        onClick={() => {
                          setCatRedirectMode('course');
                          if (courses.length > 0 && !(editingCat.cta_url || '').startsWith('/courses/')) {
                            const first = courses[0];
                            setEditingCat({
                              ...editingCat,
                              cta_url: `/courses/${first.slug}`,
                              cta_label: editingCat.cta_label || `View ${first.title}`,
                            });
                          }
                        }}
                        className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold border flex items-center justify-center gap-1.5 ${
                          catRedirectMode === 'course'
                            ? 'bg-brand-600/20 border-brand-500 text-brand-300'
                            : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-white'
                        }`}
                      >
                        <BookOpen className="w-3.5 h-3.5" /> Course
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setCatRedirectMode('whatsapp');
                          const waUrl = `https://wa.me/${catWaPhone.replace(/\D/g, '')}?text=${encodeURIComponent(catWaText)}`;
                          setEditingCat({
                            ...editingCat,
                            cta_url: waUrl,
                            cta_label: editingCat.cta_label || 'Enroll via WhatsApp Desk',
                          });
                        }}
                        className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold border flex items-center justify-center gap-1.5 ${
                          catRedirectMode === 'whatsapp'
                            ? 'bg-emerald-600/20 border-emerald-500 text-emerald-300'
                            : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-white'
                        }`}
                      >
                        <MessageCircle className="w-3.5 h-3.5" /> WhatsApp
                      </button>
                      <button
                        type="button"
                        onClick={() => setCatRedirectMode('custom')}
                        className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold border flex items-center justify-center gap-1.5 ${
                          catRedirectMode === 'custom'
                            ? 'bg-amber-500/20 border-amber-500 text-amber-300'
                            : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-white'
                        }`}
                      >
                        <Globe className="w-3.5 h-3.5" /> Custom URL
                      </button>
                    </div>

                    {catRedirectMode === 'course' && (
                      <div>
                        <label className="block text-[11px] text-slate-400 mb-1">Select Website Course</label>
                        <select
                          value={(editingCat.cta_url || '').replace('/courses/', '')}
                          onChange={(e) => {
                            const slug = e.target.value;
                            const chosen = courses.find((c) => c.slug === slug);
                            setEditingCat({
                              ...editingCat,
                              cta_url: slug ? `/courses/${slug}` : '',
                              cta_label:
                                !editingCat.cta_label || editingCat.cta_label.startsWith('View ')
                                  ? chosen
                                    ? `View ${chosen.title}`
                                    : editingCat.cta_label
                                  : editingCat.cta_label,
                            });
                          }}
                          className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                        >
                          <option value="">-- Choose a course --</option>
                          {courses.map((c) => (
                            <option key={c.id} value={c.slug}>
                              {c.title} (/courses/{c.slug})
                            </option>
                          ))}
                        </select>
                      </div>
                    )}

                    {catRedirectMode === 'whatsapp' && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <div>
                          <label className="block text-[11px] text-slate-400 mb-1">WhatsApp Number</label>
                          <input
                            type="text"
                            value={catWaPhone}
                            onChange={(e) => {
                              const phone = e.target.value;
                              setCatWaPhone(phone);
                              setEditingCat({
                                ...editingCat,
                                cta_url: `https://wa.me/${phone.replace(/\D/g, '')}?text=${encodeURIComponent(catWaText)}`,
                              });
                            }}
                            placeholder="919382557693"
                            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] text-slate-400 mb-1">Prefilled Message</label>
                          <input
                            type="text"
                            value={catWaText}
                            onChange={(e) => {
                              const text = e.target.value;
                              setCatWaText(text);
                              setEditingCat({
                                ...editingCat,
                                cta_url: `https://wa.me/${catWaPhone.replace(/\D/g, '')}?text=${encodeURIComponent(text)}`,
                              });
                            }}
                            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                          />
                        </div>
                      </div>
                    )}

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs font-semibold text-slate-300 mb-1">CTA Button Text</label>
                        <input
                          type="text"
                          value={editingCat.cta_label || ''}
                          onChange={(e) => setEditingCat({ ...editingCat, cta_label: e.target.value })}
                          placeholder="e.g. Select Class (VI to X)"
                          className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-slate-300 mb-1">Resolved CTA URL</label>
                        <input
                          type="text"
                          value={editingCat.cta_url || ''}
                          onChange={(e) => setEditingCat({ ...editingCat, cta_url: e.target.value })}
                          placeholder="/courses/... or https://wa.me/..."
                          className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-slate-300 mb-1">Display Order</label>
                        <input
                          type="number"
                          min={0}
                          value={editingCat.order ?? 0}
                          onChange={(e) => setEditingCat({ ...editingCat, order: Number(e.target.value) })}
                          className="w-full px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                        />
                      </div>
                      <div className="flex items-end pb-1.5">
                        <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={editingCat.is_published ?? true}
                            onChange={(e) => setEditingCat({ ...editingCat, is_published: e.target.checked })}
                          />
                          Visible on Homepage
                        </label>
                      </div>
                    </div>

                    {/* Optional Card Chip, Image Caption & Secondary Button */}
                    <div className="pt-2 border-t border-slate-800/80 space-y-2.5">
                      <label className="block text-xs font-semibold text-slate-300">Access Mode, Card Image &amp; Secondary Button (Optional)</label>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                        <div>
                          <label className="block text-[11px] text-slate-400 mb-1">Access Mode Chip</label>
                          <input
                            type="text"
                            value={editingCat.access_label || ''}
                            onChange={(e) => setEditingCat({ ...editingCat, access_label: e.target.value })}
                            placeholder="Self-Paced 24/7 + WhatsApp Doubt Desk"
                            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] text-slate-400 mb-1">Card Image URL</label>
                          <input
                            type="text"
                            value={editingCat.image_url || ''}
                            onChange={(e) => setEditingCat({ ...editingCat, image_url: e.target.value })}
                            placeholder="/images/ankit/ankit-hero.webp"
                            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] text-slate-400 mb-1">Image Overlay Title</label>
                          <input
                            type="text"
                            value={editingCat.highlight_title || ''}
                            onChange={(e) => setEditingCat({ ...editingCat, highlight_title: e.target.value })}
                            placeholder="e.g. Class 11 & 12 Masterclass"
                            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] text-slate-400 mb-1">Image Price Pill</label>
                          <input
                            type="text"
                            value={editingCat.highlight_price || ''}
                            onChange={(e) => setEditingCat({ ...editingCat, highlight_price: e.target.value })}
                            placeholder="e.g. ₹5,500"
                            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] text-slate-400 mb-1">Secondary Button Text</label>
                          <input
                            type="text"
                            value={editingCat.secondary_cta_label || ''}
                            onChange={(e) => setEditingCat({ ...editingCat, secondary_cta_label: e.target.value })}
                            placeholder="e.g. Ask on WhatsApp or Browse Official Books"
                            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] text-slate-400 mb-1">Secondary Button URL</label>
                          <input
                            type="text"
                            value={editingCat.secondary_cta_url || ''}
                            onChange={(e) => setEditingCat({ ...editingCat, secondary_cta_url: e.target.value })}
                            placeholder="/books or https://wa.me/..."
                            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white"
                          />
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="flex justify-between items-center gap-2 pt-3 border-t border-slate-800">
                    {editingCat.id ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => setDeleteCatTarget(editingCat)}
                        className="border-rose-500/40 text-rose-400 hover:bg-rose-500/10 gap-1"
                      >
                        <Trash2 className="w-3.5 h-3.5" /> Remove Card
                      </Button>
                    ) : (
                      <div />
                    )}
                    <div className="flex gap-2">
                      <Button type="button" size="sm" variant="outline" onClick={() => setEditingCat(null)}>
                        Back
                      </Button>
                      <Button type="submit" size="sm" disabled={isSavingCat} className="bg-brand-600 text-white">
                        {isSavingCat ? 'Saving...' : 'Save Category'}
                      </Button>
                    </div>
                  </div>
                </form>

                {/* RIGHT: LIVE PARALLEL CARD PREVIEW */}
                <div className="space-y-2.5 lg:sticky lg:top-0">
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span className="font-semibold uppercase tracking-wider text-amber-400 flex items-center gap-1.5">
                      <Eye className="w-3.5 h-3.5" /> Live Homepage Card Preview
                    </span>
                    {!(editingCat.is_published ?? true) && (
                      <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px]">Hidden Draft</span>
                    )}
                  </div>

                  <div className="relative rounded-3xl bg-[#0B1426] border border-slate-700/80 p-6 pt-8 shadow-2xl flex flex-col justify-between min-h-[420px]">
                    {/* Top Floating Pill */}
                    {editingCat.badge && (
                      <div className="absolute -top-3 left-1/2 -translate-x-1/2 px-4 py-1 rounded-full bg-gradient-to-r from-amber-400 to-amber-300 text-slate-950 text-[10px] font-black uppercase tracking-wider shadow-md whitespace-nowrap">
                        {editingCat.badge}
                      </div>
                    )}

                    <div>
                      {(editingCat.subtitle || editingCat.badge) && (
                        <div className="text-[11px] font-bold uppercase tracking-wider text-sky-400 mb-1.5">
                          {editingCat.subtitle || editingCat.badge}
                        </div>
                      )}
                      <h4 className="text-xl font-extrabold text-white leading-snug">
                        {editingCat.name || 'Category Title'}
                      </h4>
                      <p className="text-xs text-slate-300 mt-2 leading-relaxed">
                        {editingCat.tagline || 'Your category tagline will appear here on the landing page.'}
                      </p>

                      {editingCat.access_label && (
                        <div className="mt-3 rounded-xl bg-slate-900/80 border border-white/10 px-3 py-2">
                          <div className="text-[9px] uppercase tracking-wider text-slate-400">Access Mode</div>
                          <div className="text-[11px] font-semibold text-white">{editingCat.access_label}</div>
                        </div>
                      )}

                      {(editingCat.image_url || editingCat.highlight_title || editingCat.highlight_price) && (
                        <div className="relative rounded-2xl overflow-hidden mt-3 border border-white/10 bg-slate-900 h-28 flex items-end p-3">
                          <div className="relative z-10 w-full flex items-center justify-between gap-2">
                            <span className="text-xs font-bold text-white truncate">
                              {editingCat.highlight_title || editingCat.name || 'Course Preview'}
                            </span>
                            {editingCat.highlight_price && (
                              <span className="px-2 py-0.5 rounded-full bg-amber-400 text-slate-950 font-black text-[10px] shrink-0">
                                {editingCat.highlight_price}
                              </span>
                            )}
                          </div>
                        </div>
                      )}

                      {/* Preview Features */}
                      <ul className="mt-5 pt-4 border-t border-white/10 space-y-2.5">
                        {(catFeaturesDraft.filter((f) => f.text.trim()).length > 0
                          ? catFeaturesDraft.filter((f) => f.text.trim())
                          : [{ text: 'Add bullet points on the left to preview them here' }]
                        ).map((feat, idx) => (
                          <li key={idx} className="flex items-start gap-2.5 text-xs text-slate-200">
                            <span className="w-4 h-4 rounded-full bg-emerald-500/20 text-emerald-400 flex items-center justify-center shrink-0 mt-0.5">
                              <Check className="w-2.5 h-2.5" />
                            </span>
                            <span>{feat.text}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    {/* Preview CTA Footer */}
                    <div className="mt-6 pt-4 border-t border-white/10 space-y-2">
                      <div className="w-full py-2.5 px-4 rounded-full bg-gradient-to-r from-rose-600 to-pink-600 text-white text-xs font-bold text-center flex items-center justify-center gap-2 shadow-lg">
                        {catRedirectMode === 'whatsapp' && <MessageCircle className="w-3.5 h-3.5" />}
                        <span>{editingCat.cta_label || 'Explore Courses'}</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </div>
                      {editingCat.secondary_cta_label && (
                        <div className="w-full py-2 px-4 rounded-full bg-white/5 border border-white/15 text-slate-200 text-[11px] font-semibold text-center">
                          {editingCat.secondary_cta_label}
                        </div>
                      )}
                      <p className="text-[10px] text-slate-400 text-center truncate">
                        Redirects to: <span className="text-slate-300">{editingCat.cta_url || 'Not set'}</span>
                      </p>
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              <div className="space-y-2">
                <div className="flex justify-end">
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => openCategoryEditor(null)}
                    className="bg-brand-600 text-white gap-1 text-xs"
                  >
                    <Plus className="w-3.5 h-3.5" /> New Category
                  </Button>
                </div>
                {categoriesFull.length === 0 ? (
                  <p className="text-xs text-slate-400 py-6 text-center">No course categories found.</p>
                ) : (
                  categoriesFull.map((cat) => (
                    <div
                      key={cat.id}
                      className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-3"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <p className="text-xs font-bold text-white truncate">{cat.name}</p>
                          {cat.is_published === false && (
                            <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] text-slate-400">Hidden</span>
                          )}
                        </div>
                        <p className="text-[11px] text-slate-400 truncate">
                          {cat.badge ? `${cat.badge} · ` : ''}{cat.tagline || 'No tagline'}
                        </p>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => openCategoryEditor(cat)}
                          className="h-7 px-2.5 text-xs border-slate-700 text-slate-200"
                        >
                          <Edit2 className="w-3 h-3 mr-1" /> Edit
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => setDeleteCatTarget(cat)}
                          className="h-7 px-2.5 text-xs border-rose-500/40 text-rose-400 hover:bg-rose-500/10"
                        >
                          <Trash2 className="w-3 h-3 mr-1" /> Remove
                        </Button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </Card>
        </div>
      )}

      <ConfirmDialog
        open={!!deleteCatTarget}
        onClose={() => setDeleteCatTarget(null)}
        title="Remove Homepage Category"
        description={`Are you sure you want to remove "${deleteCatTarget?.name}" from the homepage?`}
        confirmText="Remove"
        variant="danger"
        isLoading={isDeletingCat}
        onConfirm={() => {
          setEditingCat(null);
          handleDeleteCategory();
        }}
      />
    </div>
  );
}

export default function AdminCoursesPage() {
  return (
    <Suspense
      fallback={
        <div className="py-20 flex justify-center text-slate-400">
          <Loader2 className="w-6 h-6 animate-spin" />
        </div>
      }
    >
      <AdminCoursesWorkspace />
    </Suspense>
  );
}
