'use client';

import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  MessageSquare,
  Sparkles,
  Send,
  HelpCircle,
  CheckCircle2,
  Clock,
  CheckCircle,
  AlertCircle,
  Loader2,
  ImageIcon,
  Upload,
  X,
} from 'lucide-react';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { apiClient } from '@/lib/api-client';
import { validateUploadFile, formatUploadErrorMessage } from '@/lib/upload-utils';
import { asList } from '@/lib/api-utils';

interface SubjectOption {
  id: string | number;
  name: string;
}

interface DoubtRecord {
  id: string;
  title: string;
  question_text: string;
  image_url?: string | null;
  subject?: string | number;
  subject_name?: string;
  status: 'OPEN' | 'RESOLVED';
  reply_text?: string | null;
  replied_by_name?: string | null;
  replied_at?: string | null;
  created_at: string;
}

export default function DoubtSolverPage() {
  const [doubts, setDoubts] = useState<DoubtRecord[]>([]);
  const [subjects, setSubjects] = useState<SubjectOption[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  // Form inputs
  const [title, setTitle] = useState('');
  const [subjectId, setSubjectId] = useState('');
  const [questionText, setQuestionText] = useState('');
  const [imageUrl, setImageUrl] = useState('');

  // Image uploader state
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [isUploadingImage, setIsUploadingImage] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [imageUploadError, setImageUploadError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setIsLoading(true);
    try {
      const [dRes, sRes] = await Promise.all([
        apiClient.get<DoubtRecord[] | { results: DoubtRecord[] }>('/doubts/my/').catch(() => []),
        apiClient.get<SubjectOption[] | { results: SubjectOption[] }>('/academics/subjects/').catch(() => []),
      ]);
      const loadedDoubts = asList<DoubtRecord>(dRes);
      const loadedSubjects = asList<SubjectOption>(sRes);

      setDoubts(loadedDoubts);
      setSubjects(loadedSubjects);
      if (loadedSubjects.length > 0 && !subjectId) {
        setSubjectId(String(loadedSubjects[0].id));
      }
    } catch {
      setFeedback({ type: 'error', message: 'Failed to load your doubts.' });
    } finally {
      setIsLoading(false);
    }
  }, [subjectId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleImageUpload = async (file: File) => {
    setImageUploadError(null);
    const validation = validateUploadFile(file, {
      kind: 'IMAGE',
      maxSizeBytes: 5 * 1024 * 1024,
    });
    if (!validation.valid) {
      setImageUploadError(validation.error || 'Please select a valid image file (JPG, PNG, WebP up to 5 MB).');
      return;
    }

    setIsUploadingImage(true);
    try {
      const formData = new FormData();
      formData.append('image', file);
      const res = await apiClient.post<{ image_url: string; success?: boolean }>(
        '/doubts/upload-image/',
        formData
      );
      if (res?.image_url) {
        setImageUrl(res.image_url);
      } else {
        setImageUploadError('Upload succeeded but no image URL was returned.');
      }
    } catch (err: unknown) {
      const msg = formatUploadErrorMessage(err);
      setImageUploadError(msg);
    } finally {
      setIsUploadingImage(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !questionText.trim() || !subjectId) {
      setFeedback({ type: 'error', message: 'Please fill in all required fields.' });
      return;
    }

    setIsSubmitting(true);
    try {
      await apiClient.post('/doubts/', {
        title: title.trim(),
        subject: subjectId,
        question_text: questionText.trim(),
        image_url: imageUrl.trim() || null,
      });

      setFeedback({
        type: 'success',
        message: 'Your doubt has been submitted. Our JEE faculty will review and post a solution soon.',
      });
      setTitle('');
      setQuestionText('');
      setImageUrl('');
      loadData();
    } catch {
      setFeedback({ type: 'error', message: 'Failed to submit doubt. Please try again.' });
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-8 max-w-4xl mx-auto pb-12">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white flex items-center gap-2">
          <MessageSquare className="w-6 h-6 text-brand-400" />
          <span>JEE 24/7 Doubt Resolution</span>
        </h1>
        <p className="text-sm text-slate-400 mt-1">
          Ask physics, chemistry, or mathematics questions and receive verified step-by-step solutions from faculty educators.
        </p>
      </div>

      {feedback && (
        <div
          className={`p-4 rounded-xl flex items-center justify-between gap-3 text-sm border ${
            feedback.type === 'success'
              ? 'bg-emerald-500/10 border-emerald-500/20 text-emerald-400'
              : 'bg-rose-500/10 border-rose-500/20 text-rose-400'
          }`}
        >
          <div className="flex items-center gap-2">
            {feedback.type === 'success' ? (
              <CheckCircle className="w-4 h-4" />
            ) : (
              <AlertCircle className="w-4 h-4" />
            )}
            {feedback.message}
          </div>
          <button
            onClick={() => setFeedback(null)}
            className="text-xs opacity-70 hover:opacity-100 uppercase tracking-wider"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Doubt Submission Form */}
      <Card className="p-6 bg-slate-900/60 border-slate-800 shadow-xl">
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-brand-400 uppercase tracking-wider">
            <Sparkles className="w-4 h-4" />
            <span>Ask a New Doubt</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-slate-300 mb-1">
                Question Title / Concept *
              </label>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Confusion with Conservation of Angular Momentum in rolling problem"
                className="w-full bg-slate-950 border border-slate-800 rounded-xl px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-brand-500"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1">
                Subject *
              </label>
              <select
                required
                value={subjectId}
                onChange={(e) => setSubjectId(e.target.value)}
                className="w-full bg-slate-950 border border-slate-800 rounded-xl px-3.5 py-2.5 text-sm text-white focus:outline-none focus:border-brand-500"
              >
                {(subjects || []).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1">
              Detailed Description & Where You Are Stuck *
            </label>
            <textarea
              rows={4}
              required
              value={questionText}
              onChange={(e) => setQuestionText(e.target.value)}
              placeholder="Paste problem text, state given values, or describe what you tried and where your approach diverges..."
              className="w-full bg-slate-950 border border-slate-800 rounded-xl p-3.5 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-brand-500 resize-none leading-relaxed"
            />
          </div>

          {/* Image Picker */}
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-xs font-medium text-slate-300 flex items-center gap-1.5">
                <ImageIcon className="w-3.5 h-3.5 text-brand-400" />
                <span>Attach Problem Screenshot or Diagram (Optional)</span>
              </label>
              <span className="text-[11px] text-slate-500">Max 5MB (JPG, PNG, WebP)</span>
            </div>

            {imageUrl ? (
              /* Attached Image Preview */
              <div className="flex items-center justify-between gap-3 p-3 bg-slate-950 border border-slate-800 rounded-xl">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="relative w-14 h-14 rounded-lg overflow-hidden bg-slate-900 border border-slate-800 shrink-0">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={imageUrl}
                      alt="Doubt attachment"
                      className="w-full h-full object-cover"
                    />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-slate-200 flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                      <span>Diagram Attached</span>
                    </p>
                    <a
                      href={imageUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[11px] text-brand-400 hover:text-brand-300 truncate block underline mt-0.5"
                    >
                      View full image
                    </a>
                  </div>
                </div>

                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setImageUrl('');
                    setImageUploadError(null);
                  }}
                  className="text-slate-400 hover:text-rose-400 hover:bg-rose-950/30 gap-1 text-xs shrink-0"
                >
                  <X className="w-4 h-4" />
                  <span>Remove</span>
                </Button>
              </div>
            ) : (
              /* Dropzone / Picker */
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  if (!isUploadingImage) setDragActive(true);
                }}
                onDragLeave={(e) => {
                  e.preventDefault();
                  setDragActive(false);
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragActive(false);
                  if (e.dataTransfer.files?.[0]) {
                    handleImageUpload(e.dataTransfer.files[0]);
                  }
                }}
                onClick={() => !isUploadingImage && fileInputRef.current?.click()}
                className={`border-2 border-dashed rounded-xl p-4 text-center cursor-pointer transition-all ${
                  dragActive
                    ? 'border-brand-500 bg-brand-500/10'
                    : 'border-slate-800 hover:border-slate-700 bg-slate-950/60'
                } ${isUploadingImage ? 'opacity-60 cursor-not-allowed' : ''}`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  className="hidden"
                  disabled={isUploadingImage || isSubmitting}
                  onChange={(e) => {
                    if (e.target.files?.[0]) {
                      handleImageUpload(e.target.files[0]);
                    }
                  }}
                />

                {isUploadingImage ? (
                  <div className="flex flex-col items-center justify-center gap-1.5 py-2">
                    <Loader2 className="w-5 h-5 text-brand-400 animate-spin" />
                    <span className="text-xs font-medium text-slate-300">
                      Uploading diagram to secure storage...
                    </span>
                  </div>
                ) : (
                  <div className="flex flex-col items-center justify-center gap-1 py-1">
                    <div className="w-8 h-8 rounded-full bg-slate-900 border border-slate-800 flex items-center justify-center text-slate-400">
                      <Upload className="w-4 h-4 text-slate-300" />
                    </div>
                    <p className="text-xs text-slate-300">
                      <span className="text-brand-400 underline font-medium">Click to upload</span> or drag and drop problem image
                    </p>
                    <p className="text-[11px] text-slate-500">PNG, JPG, or WebP up to 5 MB</p>
                  </div>
                )}
              </div>
            )}

            {imageUploadError && (
              <div className="flex items-center gap-1.5 mt-2 text-xs text-rose-400 bg-rose-950/30 border border-rose-900/40 p-2 rounded-lg">
                <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                <span>{imageUploadError}</span>
              </div>
            )}
          </div>

          <div className="flex items-center justify-between pt-2 border-t border-slate-800/80">
            <span className="text-xs text-slate-500 flex items-center gap-1.5">
              <HelpCircle className="w-3.5 h-3.5 text-slate-400" />
              Verified faculty responses directly posted to your dashboard
            </span>
            <Button
              type="submit"
              disabled={isSubmitting}
              className="bg-brand-500 hover:bg-brand-600 text-white gap-2 font-medium"
            >
              {isSubmitting ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Send className="w-4 h-4" />
              )}
              <span>Submit Question</span>
            </Button>
          </div>
        </form>
      </Card>

      {/* Previous Doubts List */}
      <div className="space-y-4">
        <h2 className="text-lg font-bold text-slate-100 flex items-center gap-2">
          <span>Your Submitted Doubts</span>
          <span className="text-xs text-slate-400 font-normal">({doubts?.length || 0})</span>
        </h2>

        {isLoading ? (
          <div className="p-8 text-center text-slate-500 flex items-center justify-center gap-2">
            <Loader2 className="w-5 h-5 animate-spin text-brand-400" />
            <span className="text-xs">Loading your doubt history...</span>
          </div>
        ) : (doubts?.length || 0) === 0 ? (
          <Card className="p-8 text-center bg-slate-900/40 border-slate-800">
            <p className="text-sm font-medium text-slate-300">You haven&apos;t asked any doubts yet</p>
            <p className="text-xs text-slate-500 mt-1">
              Submit your first physics, chemistry, or math question above.
            </p>
          </Card>
        ) : (
          <div className="space-y-4">
            {(doubts || []).map((d) => (
              <Card key={d.id} className="p-5 bg-slate-900/50 border-slate-800 space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div className="flex items-center gap-2">
                    <Badge
                      className={
                        d.status === 'RESOLVED'
                          ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                          : 'bg-amber-500/10 text-amber-400 border-amber-500/20'
                      }
                    >
                      {d.status === 'RESOLVED' ? 'Solved by Faculty' : 'Under Review'}
                    </Badge>
                    {d.subject_name && (
                      <Badge variant="outline" className="border-slate-700 bg-slate-800/40 text-slate-300 text-xs">
                        {d.subject_name}
                      </Badge>
                    )}
                  </div>
                  <span className="text-xs text-slate-500 flex items-center gap-1">
                    <Clock className="w-3 h-3" />
                    {new Date(d.created_at).toLocaleString('en-IN', {
                      dateStyle: 'medium',
                      timeStyle: 'short',
                    })}
                  </span>
                </div>

                <div>
                  <h3 className="text-base font-semibold text-slate-100">{d.title}</h3>
                  <p className="text-xs sm:text-sm text-slate-300 mt-1 whitespace-pre-wrap leading-relaxed">
                    {d.question_text}
                  </p>
                </div>

                {d.image_url && (
                  <div className="pt-1">
                    <a
                      href={d.image_url}
                      target="_blank"
                      rel="noreferrer"
                      className="group inline-flex items-center gap-2.5 p-2 bg-slate-950 border border-slate-800 rounded-xl hover:border-slate-700 transition-colors"
                    >
                      <div className="relative w-10 h-10 rounded-lg overflow-hidden bg-slate-900 border border-slate-800 shrink-0">
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={d.image_url}
                          alt="Doubt attachment"
                          className="w-full h-full object-cover"
                        />
                      </div>
                      <span className="text-xs text-brand-400 group-hover:text-brand-300 underline font-medium">
                        View Attached Screenshot / Diagram
                      </span>
                    </a>
                  </div>
                )}

                {/* Faculty Reply */}
                {d.reply_text ? (
                  <div className="mt-3 p-4 rounded-xl bg-emerald-950/20 border border-emerald-900/30 text-xs sm:text-sm text-emerald-300 space-y-1.5">
                    <div className="font-semibold text-emerald-200 flex items-center gap-1.5">
                      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                      Faculty Solution from {d.replied_by_name || 'Admin'}
                    </div>
                    <p className="text-slate-200 whitespace-pre-wrap leading-relaxed font-sans text-xs sm:text-sm">
                      {d.reply_text}
                    </p>
                    {d.replied_at && (
                      <div className="text-[10px] text-emerald-500/80 pt-1">
                        Answered on {new Date(d.replied_at).toLocaleString()}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="text-xs text-slate-500 italic bg-slate-950/60 p-3 rounded-lg border border-slate-800">
                    A faculty instructor is reviewing this doubt. Solution will appear here once answered.
                  </div>
                )}
              </Card>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
