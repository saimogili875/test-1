'use client';

import React, { useEffect, useState, useCallback } from 'react';
import {
  ChevronRight,
  ChevronDown,
  FolderTree,
  Plus,
  Search,
  X,
  Check,
  Loader2,
  BookOpen,
  Layers,
  GraduationCap,
} from 'lucide-react';
import { apiClient, ApiError } from '@/lib/api-client';
import { asList } from '@/lib/api-utils';
import { Button } from '@/components/ui/button';

export interface CourseTreeChapter {
  id: string;
  name: string;
  slug: string;
  order: number;
  counts?: {
    modules: number;
    lectures: number;
    dpps: number;
    short_notes: number;
  };
}

export interface CourseTreeSubject {
  id: number;
  name: string;
  slug: string;
  chapters: CourseTreeChapter[];
}

export interface CourseTreeClass {
  id: string;
  name: string;
  slug: string;
  code: string;
  subjects: CourseTreeSubject[];
}

export interface CourseTreeResponse {
  course_id: string;
  course_title: string;
  classes: CourseTreeClass[];
}

export interface LocationPickerResult {
  courseId?: string;
  courseTitle?: string;
  classId: string;
  className: string;
  subjectId: number;
  subjectName: string;
  chapterId: string;
  chapterName: string;
}

interface CourseSummary {
  id: string;
  title: string;
  slug: string;
}

interface LocationPickerModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSelect: (loc: LocationPickerResult) => void;
  courseId?: string;
  courseTitle?: string;
  title?: string;
  initialClassId?: string;
  initialSubjectId?: number | string;
  initialChapterId?: string;
}

export const LocationPickerModal: React.FC<LocationPickerModalProps> = ({
  isOpen,
  onClose,
  onSelect,
  courseId,
  courseTitle,
  title = 'Choose Location (Class > Subject > Chapter)',
  initialClassId,
  initialSubjectId,
  initialChapterId,
}) => {
  const [courses, setCourses] = useState<CourseSummary[]>([]);
  const [courseSearch, setCourseSearch] = useState('');
  const [activeCourseId, setActiveCourseId] = useState<string>(courseId || '');
  const [activeCourseTitle, setActiveCourseTitle] = useState<string>(courseTitle || '');

  const [tree, setTree] = useState<CourseTreeClass[]>([]);
  const [isLoadingCourses, setIsLoadingCourses] = useState(false);
  const [isLoadingTree, setIsLoadingTree] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [expandedClasses, setExpandedClasses] = useState<Record<string, boolean>>({});
  const [expandedSubjects, setExpandedSubjects] = useState<Record<number, boolean>>({});
  const [selectedLoc, setSelectedLoc] = useState<LocationPickerResult | null>(null);

  // Inline "+" creation state
  const [addingSubjectForClass, setAddingSubjectForClass] = useState<string | null>(null);
  const [newSubjectName, setNewSubjectName] = useState('');
  const [addingChapterForSubject, setAddingChapterForSubject] = useState<number | null>(null);
  const [newChapterName, setNewChapterName] = useState('');
  const [isSubmittingInline, setIsSubmittingInline] = useState(false);

  const loadTreeForCourse = useCallback(
    async (cId: string) => {
      if (!cId) return;
      setIsLoadingTree(true);
      setErrorMsg(null);
      try {
        const res = await apiClient.get<CourseTreeResponse>(`/admin-panel/courses/${cId}/tree/`);
        const classes = res.classes || [];
        setTree(classes);
        setActiveCourseTitle(res.course_title || activeCourseTitle);

        const nextExpandedCls: Record<string, boolean> = {};
        const nextExpandedSubj: Record<number, boolean> = {};
        for (const cls of classes) {
          if (initialClassId ? cls.id === initialClassId : classes.length <= 2) {
            nextExpandedCls[cls.id] = true;
          }
          for (const subj of cls.subjects) {
            if (initialSubjectId ? String(subj.id) === String(initialSubjectId) : true) {
              nextExpandedSubj[subj.id] = true;
            }
            if (initialChapterId) {
              const foundCh = subj.chapters.find((ch) => ch.id === initialChapterId);
              if (foundCh) {
                nextExpandedCls[cls.id] = true;
                nextExpandedSubj[subj.id] = true;
                setSelectedLoc({
                  courseId: cId,
                  courseTitle: res.course_title,
                  classId: cls.id,
                  className: cls.name,
                  subjectId: subj.id,
                  subjectName: subj.name,
                  chapterId: foundCh.id,
                  chapterName: foundCh.name,
                });
              }
            }
          }
        }
        setExpandedClasses(nextExpandedCls);
        setExpandedSubjects(nextExpandedSubj);
      } catch (err) {
        const msg = err instanceof ApiError ? err.message : 'Failed to load course tree.';
        setErrorMsg(msg);
      } finally {
        setIsLoadingTree(false);
      }
    },
    [activeCourseTitle, initialChapterId, initialClassId, initialSubjectId]
  );

  useEffect(() => {
    if (!isOpen) return;
    setErrorMsg(null);
    setSelectedLoc(null);
    setAddingSubjectForClass(null);
    setAddingChapterForSubject(null);
    setNewSubjectName('');
    setNewChapterName('');

    if (courseId) {
      setActiveCourseId(courseId);
      setActiveCourseTitle(courseTitle || '');
      loadTreeForCourse(courseId);
    } else {
      setActiveCourseId('');
      setTree([]);
      setIsLoadingCourses(true);
      apiClient
        .get<CourseSummary[]>('/admin-panel/courses/?page_size=100')
        .then((res) => {
          setCourses(asList<CourseSummary>(res));
        })
        .catch(() => {
          setErrorMsg('Failed to load courses list.');
        })
        .finally(() => setIsLoadingCourses(false));
    }
  }, [isOpen, courseId, courseTitle, loadTreeForCourse]);

  if (!isOpen) return null;

  const handleSelectCourse = (c: CourseSummary) => {
    setActiveCourseId(c.id);
    setActiveCourseTitle(c.title);
    setSelectedLoc(null);
    loadTreeForCourse(c.id);
  };

  const handleCreateSubject = async (classId: string) => {
    if (!activeCourseId || !newSubjectName.trim()) return;
    setIsSubmittingInline(true);
    setErrorMsg(null);
    try {
      const created = await apiClient.post<{ id: number; name: string }>(
        `/admin-panel/courses/${activeCourseId}/add-subject/`,
        { academic_class: classId, name: newSubjectName.trim() }
      );
      setAddingSubjectForClass(null);
      setNewSubjectName('');
      await loadTreeForCourse(activeCourseId);
      setExpandedClasses((p) => ({ ...p, [classId]: true }));
      if (created?.id) {
        setExpandedSubjects((p) => ({ ...p, [created.id]: true }));
      }
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Could not add subject.');
    } finally {
      setIsSubmittingInline(false);
    }
  };

  const handleCreateChapter = async (cls: CourseTreeClass, subj: CourseTreeSubject) => {
    if (!activeCourseId || !newChapterName.trim()) return;
    setIsSubmittingInline(true);
    setErrorMsg(null);
    try {
      const created = await apiClient.post<{ id: string; name: string }>(
        `/admin-panel/courses/${activeCourseId}/add-chapter/`,
        { subject: subj.id, name: newChapterName.trim() }
      );
      setAddingChapterForSubject(null);
      setNewChapterName('');
      await loadTreeForCourse(activeCourseId);
      setExpandedClasses((p) => ({ ...p, [cls.id]: true }));
      setExpandedSubjects((p) => ({ ...p, [subj.id]: true }));
      if (created?.id) {
        setSelectedLoc({
          courseId: activeCourseId,
          courseTitle: activeCourseTitle,
          classId: cls.id,
          className: cls.name,
          subjectId: subj.id,
          subjectName: subj.name,
          chapterId: created.id,
          chapterName: created.name,
        });
      }
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Could not add chapter.');
    } finally {
      setIsSubmittingInline(false);
    }
  };

  const filteredCourses = courses.filter((c) =>
    c.title.toLowerCase().includes(courseSearch.trim().toLowerCase())
  );

  return (
    <div className="fixed inset-0 z-[70] bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-2xl bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[85vh]">
        {/* Header */}
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between gap-3 bg-slate-950/60">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-brand-500/15 border border-brand-500/30 flex items-center justify-center text-brand-400">
              <FolderTree className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-100">{title}</h3>
              {activeCourseTitle && (
                <p className="text-[11px] text-slate-400">
                  Course: <span className="text-brand-400 font-semibold">{activeCourseTitle}</span>
                </p>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {errorMsg && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
              {errorMsg}
            </div>
          )}

          {/* Step 1: Course Picker if no courseId prop */}
          {!courseId && (
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <label className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                  {activeCourseId ? '1. Course Selected' : '1. Pick a Course'}
                </label>
                {activeCourseId && (
                  <button
                    type="button"
                    onClick={() => {
                      setActiveCourseId('');
                      setActiveCourseTitle('');
                      setTree([]);
                      setSelectedLoc(null);
                    }}
                    className="text-xs text-brand-400 hover:underline font-medium"
                  >
                    Switch Course
                  </button>
                )}
              </div>

              {!activeCourseId && (
                <>
                  <div className="relative">
                    <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={courseSearch}
                      onChange={(e) => setCourseSearch(e.target.value)}
                      placeholder="Search courses..."
                      className="w-full pl-9 pr-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-200 focus:outline-none focus:border-brand-500"
                    />
                  </div>
                  {isLoadingCourses ? (
                    <div className="py-8 flex justify-center text-slate-400">
                      <Loader2 className="w-5 h-5 animate-spin" />
                    </div>
                  ) : filteredCourses.length === 0 ? (
                    <p className="text-xs text-slate-400 py-4 text-center">No courses found.</p>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-60 overflow-y-auto pr-1">
                      {filteredCourses.map((c) => (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => handleSelectCourse(c)}
                          className="p-3 rounded-xl border border-slate-800 bg-slate-950/70 hover:border-brand-500/50 hover:bg-brand-500/5 text-left transition-all flex items-center justify-between gap-2"
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            <GraduationCap className="w-4 h-4 text-brand-400 shrink-0" />
                            <span className="text-xs font-semibold text-slate-200 truncate">{c.title}</span>
                          </div>
                          <ChevronRight className="w-4 h-4 text-slate-500 shrink-0" />
                        </button>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {/* Step 2: Class > Subject > Chapter Tree */}
          {activeCourseId && (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                  Class &gt; Subject &gt; Chapter
                </span>
                <span className="text-[11px] text-slate-500">Use + to create without duplicates</span>
              </div>

              {isLoadingTree ? (
                <div className="py-10 flex items-center justify-center gap-2 text-slate-400 text-xs">
                  <Loader2 className="w-4 h-4 animate-spin" /> Loading syllabus tree...
                </div>
              ) : tree.length === 0 ? (
                <div className="p-5 rounded-xl bg-slate-950 border border-slate-800 text-center space-y-2">
                  <p className="text-xs text-slate-300 font-medium">
                    No eligible classes selected on this course yet.
                  </p>
                  <p className="text-[11px] text-slate-500">
                    Open the Course Overview tab and tick one or more classes first.
                  </p>
                </div>
              ) : (
                <div className="space-y-2">
                  {tree.map((cls) => {
                    const clsOpen = !!expandedClasses[cls.id];
                    return (
                      <div key={cls.id} className="rounded-xl border border-slate-800 bg-slate-950/60 overflow-hidden">
                        {/* Class row */}
                        <div className="px-3.5 py-2.5 flex items-center justify-between gap-2 bg-slate-900/60">
                          <button
                            type="button"
                            onClick={() => setExpandedClasses((p) => ({ ...p, [cls.id]: !p[cls.id] }))}
                            className="flex items-center gap-2 text-xs font-bold text-slate-100 flex-1 text-left"
                          >
                            {clsOpen ? (
                              <ChevronDown className="w-4 h-4 text-slate-400" />
                            ) : (
                              <ChevronRight className="w-4 h-4 text-slate-400" />
                            )}
                            <Layers className="w-3.5 h-3.5 text-brand-400" />
                            <span>{cls.name}</span>
                            <span className="text-[10px] text-slate-500 font-normal">
                              ({cls.subjects.length} subjects)
                            </span>
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setExpandedClasses((p) => ({ ...p, [cls.id]: true }));
                              setAddingSubjectForClass(addingSubjectForClass === cls.id ? null : cls.id);
                              setNewSubjectName('');
                            }}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-semibold bg-brand-500/15 text-brand-300 hover:bg-brand-500/25 border border-brand-500/30"
                          >
                            <Plus className="w-3 h-3" /> Subject
                          </button>
                        </div>

                        {clsOpen && (
                          <div className="p-2.5 space-y-2">
                            {/* Inline + Subject form */}
                            {addingSubjectForClass === cls.id && (
                              <div className="flex items-center gap-2 p-2 rounded-lg bg-slate-900 border border-brand-500/30">
                                <input
                                  type="text"
                                  value={newSubjectName}
                                  onChange={(e) => setNewSubjectName(e.target.value)}
                                  placeholder={`New subject in ${cls.name} (e.g. Physics)`}
                                  className="flex-1 bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-brand-500"
                                  onKeyDown={(e) => {
                                    if (e.key === 'Enter') {
                                      e.preventDefault();
                                      handleCreateSubject(cls.id);
                                    }
                                  }}
                                />
                                <Button
                                  size="sm"
                                  disabled={isSubmittingInline || !newSubjectName.trim()}
                                  onClick={() => handleCreateSubject(cls.id)}
                                  className="h-7 px-3 text-xs bg-brand-600 hover:bg-brand-500"
                                >
                                  Add
                                </Button>
                              </div>
                            )}

                            {cls.subjects.length === 0 ? (
                              <p className="text-[11px] text-slate-500 px-3 py-1.5">
                                No subjects in {cls.name} for this course yet. Click + Subject above.
                              </p>
                            ) : (
                              cls.subjects.map((subj) => {
                                const subjOpen = !!expandedSubjects[subj.id];
                                return (
                                  <div
                                    key={subj.id}
                                    className="rounded-lg border border-slate-800/80 bg-slate-900/40 overflow-hidden ml-2"
                                  >
                                    <div className="px-3 py-2 flex items-center justify-between gap-2">
                                      <button
                                        type="button"
                                        onClick={() =>
                                          setExpandedSubjects((p) => ({ ...p, [subj.id]: !p[subj.id] }))
                                        }
                                        className="flex items-center gap-2 text-xs font-semibold text-slate-200 flex-1 text-left"
                                      >
                                        {subjOpen ? (
                                          <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                                        ) : (
                                          <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
                                        )}
                                        <BookOpen className="w-3.5 h-3.5 text-emerald-400" />
                                        <span>{subj.name}</span>
                                        <span className="text-[10px] text-slate-500 font-normal">
                                          ({subj.chapters.length})
                                        </span>
                                      </button>
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setExpandedSubjects((p) => ({ ...p, [subj.id]: true }));
                                          setAddingChapterForSubject(
                                            addingChapterForSubject === subj.id ? null : subj.id
                                          );
                                          setNewChapterName('');
                                        }}
                                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20 border border-emerald-500/25"
                                      >
                                        <Plus className="w-3 h-3" /> Chapter
                                      </button>
                                    </div>

                                    {subjOpen && (
                                      <div className="px-3 pb-2.5 space-y-1.5">
                                        {addingChapterForSubject === subj.id && (
                                          <div className="flex items-center gap-2 p-1.5 rounded-lg bg-slate-950 border border-emerald-500/30 mb-1.5">
                                            <input
                                              type="text"
                                              value={newChapterName}
                                              onChange={(e) => setNewChapterName(e.target.value)}
                                              placeholder={`New chapter in ${subj.name}`}
                                              className="flex-1 bg-slate-900 border border-slate-800 rounded-md px-2 py-1 text-xs text-white focus:outline-none focus:border-emerald-500"
                                              onKeyDown={(e) => {
                                                if (e.key === 'Enter') {
                                                  e.preventDefault();
                                                  handleCreateChapter(cls, subj);
                                                }
                                              }}
                                            />
                                            <Button
                                              size="sm"
                                              disabled={isSubmittingInline || !newChapterName.trim()}
                                              onClick={() => handleCreateChapter(cls, subj)}
                                              className="h-6 px-2.5 text-[11px] bg-emerald-600 hover:bg-emerald-500"
                                            >
                                              Add
                                            </Button>
                                          </div>
                                        )}

                                        {subj.chapters.length === 0 ? (
                                          <p className="text-[11px] text-slate-500 pl-5 py-1">
                                            No chapters yet. Click + Chapter.
                                          </p>
                                        ) : (
                                          <div className="grid grid-cols-1 gap-1 pl-4">
                                            {subj.chapters.map((ch) => {
                                              const isSel = selectedLoc?.chapterId === ch.id;
                                              const loc: LocationPickerResult = {
                                                courseId: activeCourseId,
                                                courseTitle: activeCourseTitle,
                                                classId: cls.id,
                                                className: cls.name,
                                                subjectId: subj.id,
                                                subjectName: subj.name,
                                                chapterId: ch.id,
                                                chapterName: ch.name,
                                              };
                                              return (
                                                <button
                                                  key={ch.id}
                                                  type="button"
                                                  onClick={() => setSelectedLoc(loc)}
                                                  onDoubleClick={() => {
                                                    onSelect(loc);
                                                    onClose();
                                                  }}
                                                  className={`px-3 py-2 rounded-lg text-xs text-left flex items-center justify-between transition-all ${
                                                    isSel
                                                      ? 'bg-brand-500/20 border border-brand-500/50 text-white font-semibold'
                                                      : 'bg-slate-950/70 border border-slate-800/70 text-slate-300 hover:border-slate-700 hover:text-white'
                                                  }`}
                                                >
                                                  <span className="truncate">{ch.name}</span>
                                                  {isSel && <Check className="w-3.5 h-3.5 text-brand-400 shrink-0" />}
                                                </button>
                                              );
                                            })}
                                          </div>
                                        )}
                                      </div>
                                    )}
                                  </div>
                                );
                              })
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-5 py-3.5 border-t border-slate-800 bg-slate-950/60 flex items-center justify-between gap-3">
          <div className="text-xs text-slate-400 truncate">
            {selectedLoc ? (
              <span>
                Selected:{' '}
                <strong className="text-slate-100">
                  {selectedLoc.className} &gt; {selectedLoc.subjectName} &gt; {selectedLoc.chapterName}
                </strong>
              </span>
            ) : (
              'Select a chapter to confirm'
            )}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <Button variant="outline" size="sm" onClick={onClose} className="border-slate-700 text-slate-300">
              Cancel
            </Button>
            <Button
              size="sm"
              disabled={!selectedLoc}
              onClick={() => {
                if (selectedLoc) {
                  onSelect(selectedLoc);
                  onClose();
                }
              }}
              className="bg-brand-600 hover:bg-brand-500 text-white"
            >
              Confirm Location
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
};
