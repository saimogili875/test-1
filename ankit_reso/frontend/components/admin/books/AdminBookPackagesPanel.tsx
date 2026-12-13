'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import Image from 'next/image';
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  CheckCircle2,
  Edit3,
  Eye,
  FileText,
  Loader2,
  Package,
  Plus,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { apiClient } from '@/lib/api-client';
import { Field, Toggle, errMsg, ghostBtn, inputClass, primaryBtn } from '@/components/admin/ui';

export interface AdminBookSummary {
  id: string | number;
  slug: string;
  title: string;
  class_label: string;
  cover_image: string;
  digital_price: number | string;
  is_published: boolean;
  has_pdf?: boolean;
}

interface AdminPackageRecord {
  id: string | number;
  slug: string;
  title: string;
  description: string;
  cover_key: string;
  cover_image: string;
  package_price: string | number;
  gst_percent: string | number;
  is_published: boolean;
  display_order: number;
  includes: string[];
  books: Array<AdminBookSummary & { position: number }>;
  original_total: string;
  savings_amount: string;
  savings_percent: number;
}

interface QueuedNewBook {
  tempId: string;
  title: string;
  slug: string;
  class_label: string;
  digital_price: string;
  hardcopy_price: string;
  cover_image: string;
  pdf_key: string;
  is_published: boolean;
}

interface AdminBookPackagesPanelProps {
  existingBooks: AdminBookSummary[];
  onRefreshBooks: () => Promise<void> | void;
  onSuccess: (msg: string) => void;
  onError: (msg: string) => void;
}

function slugify(input: string): string {
  return input
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

async function uploadViaPresign(file: File, kind: 'IMAGE' | 'PDF'): Promise<{ key: string; public_url?: string }> {
  const presign = await apiClient.post<{
    key: string;
    upload_url: string;
    public_url?: string;
  }>('/api/admin/books/packages/presign-upload/', {
    kind,
    filename: file.name,
    content_type: file.type || (kind === 'PDF' ? 'application/pdf' : 'image/jpeg'),
    size_bytes: file.size,
  });

  const putRes = await fetch(presign.upload_url, {
    method: 'PUT',
    headers: {
      'Content-Type': file.type || (kind === 'PDF' ? 'application/pdf' : 'image/jpeg'),
    },
    body: file,
  });
  if (!putRes.ok) {
    throw new Error(`Direct R2 upload failed (${putRes.status}).`);
  }
  return { key: presign.key, public_url: presign.public_url };
}

export function AdminBookPackagesPanel({
  existingBooks,
  onRefreshBooks,
  onSuccess,
  onError,
}: AdminBookPackagesPanelProps) {
  const [packages, setPackages] = useState<AdminPackageRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [editingId, setEditingId] = useState<string | number | null>(null);
  const [title, setTitle] = useState('');
  const [slug, setSlug] = useState('');
  const [description, setDescription] = useState('');
  const [coverKey, setCoverKey] = useState('');
  const [coverPreviewUrl, setCoverPreviewUrl] = useState('');
  const [packagePrice, setPackagePrice] = useState('499.00');
  const [gstPercent, setGstPercent] = useState('18.00');
  const [displayOrder, setDisplayOrder] = useState('0');
  const [isPublished, setIsPublished] = useState(true);
  const [includes, setIncludes] = useState<string[]>([
    'Instant Digital PDF Access',
    'Step-by-step Verified Solutions',
  ]);
  const [newIncludeText, setNewIncludeText] = useState('');
  const [selectedBookIds, setSelectedBookIds] = useState<Array<string | number>>([]);
  const [queuedNewBooks, setQueuedNewBooks] = useState<QueuedNewBook[]>([]);
  const [bookSearch, setBookSearch] = useState('');

  // Inline Add-New-Book subform state
  const [showInlineBook, setShowInlineBook] = useState(false);
  const [nbTitle, setNbTitle] = useState('');
  const [nbSlug, setNbSlug] = useState('');
  const [nbClassLabel, setNbClassLabel] = useState('Class 10th');
  const [nbDigitalPrice, setNbDigitalPrice] = useState('299.00');
  const [nbCoverUrl, setNbCoverUrl] = useState('');
  const [nbPdfKey, setNbPdfKey] = useState('');
  const [uploadingCover, setUploadingCover] = useState(false);
  const [uploadingNbCover, setUploadingNbCover] = useState(false);
  const [uploadingNbPdf, setUploadingNbPdf] = useState(false);

  const [previewMode, setPreviewMode] = useState<'card' | 'detail'>('card');

  const fetchPackages = useCallback(async () => {
    try {
      setLoading(true);
      const data = await apiClient.get<AdminPackageRecord[] | { results: AdminPackageRecord[] }>(
        '/api/admin/books/packages/'
      );
      setPackages(Array.isArray(data) ? data : data.results || []);
    } catch (err) {
      onError(errMsg(err, 'Failed to load book packages.'));
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => {
    fetchPackages();
  }, [fetchPackages]);

  const resetForm = () => {
    setEditingId(null);
    setTitle('');
    setSlug('');
    setDescription('');
    setCoverKey('');
    setCoverPreviewUrl('');
    setPackagePrice('499.00');
    setGstPercent('18.00');
    setDisplayOrder('0');
    setIsPublished(true);
    setIncludes(['Instant Digital PDF Access', 'Step-by-step Verified Solutions']);
    setSelectedBookIds([]);
    setQueuedNewBooks([]);
    setShowInlineBook(false);
  };

  const loadForEdit = (pkg: AdminPackageRecord) => {
    setEditingId(pkg.id);
    setTitle(pkg.title);
    setSlug(pkg.slug);
    setDescription(pkg.description || '');
    setCoverKey(pkg.cover_key || '');
    setCoverPreviewUrl(pkg.cover_image || '');
    setPackagePrice(String(pkg.package_price));
    setGstPercent(String(pkg.gst_percent || '18.00'));
    setDisplayOrder(String(pkg.display_order || 0));
    setIsPublished(Boolean(pkg.is_published));
    setIncludes(Array.isArray(pkg.includes) ? pkg.includes : []);
    setSelectedBookIds((pkg.books || []).map((b) => b.id));
    setQueuedNewBooks([]);
    setShowInlineBook(false);
  };

  const selectedBookObjects = useMemo(() => {
    const byId = new Map(existingBooks.map((b) => [b.id, b]));
    return selectedBookIds
      .map((id) => byId.get(id))
      .filter((b): b is AdminBookSummary => Boolean(b));
  }, [existingBooks, selectedBookIds]);

  const previewBooks = useMemo(() => {
    const existingList = selectedBookObjects.map((b) => ({
      key: `existing-${b.id}`,
      title: b.title,
      class_label: b.class_label,
      cover_image: b.cover_image,
      digital_price: Number(b.digital_price || 0),
    }));
    const newList = queuedNewBooks.map((nb) => ({
      key: nb.tempId,
      title: nb.title,
      class_label: nb.class_label,
      cover_image: nb.cover_image,
      digital_price: Number(nb.digital_price || 0),
    }));
    return [...existingList, ...newList];
  }, [selectedBookObjects, queuedNewBooks]);

  const livePricing = useMemo(() => {
    const originalTotal = previewBooks.reduce((sum, b) => sum + (Number.isFinite(b.digital_price) ? b.digital_price : 0), 0);
    const pkgPrice = Number(packagePrice || 0);
    const savingsAmount = Math.max(0, originalTotal - pkgPrice);
    const savingsPercent = originalTotal > 0 && savingsAmount > 0 ? Math.round((savingsAmount / originalTotal) * 100) : 0;
    return { originalTotal, pkgPrice, savingsAmount, savingsPercent };
  }, [previewBooks, packagePrice]);

  const filteredPickerBooks = useMemo(() => {
    const q = bookSearch.trim().toLowerCase();
    return existingBooks.filter(
      (b) =>
        !selectedBookIds.includes(b.id) &&
        (!q || b.title.toLowerCase().includes(q) || b.slug.toLowerCase().includes(q))
    );
  }, [existingBooks, selectedBookIds, bookSearch]);

  const moveBook = (idx: number, dir: -1 | 1) => {
    const next = [...selectedBookIds];
    const target = idx + dir;
    if (target < 0 || target >= next.length) return;
    [next[idx], next[target]] = [next[target], next[idx]];
    setSelectedBookIds(next);
  };

  const handleQueueInlineBook = () => {
    if (!nbTitle.trim() || !nbSlug.trim()) {
      onError('New book title and slug are required.');
      return;
    }
    setQueuedNewBooks((prev) => [
      ...prev,
      {
        tempId: `nb-${Date.now()}`,
        title: nbTitle.trim(),
        slug: nbSlug.trim(),
        class_label: nbClassLabel.trim(),
        digital_price: nbDigitalPrice || '299.00',
        hardcopy_price: '0.00',
        cover_image: nbCoverUrl,
        pdf_key: nbPdfKey,
        is_published: true,
      },
    ]);
    setNbTitle('');
    setNbSlug('');
    setNbCoverUrl('');
    setNbPdfKey('');
    setShowInlineBook(false);
  };

  const handleSavePackage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !slug.trim()) {
      onError('Package title and slug are required.');
      return;
    }
    setSaving(true);
    try {
      const payload = {
        title: title.trim(),
        slug: slug.trim(),
        description: description.trim(),
        cover_key: coverKey,
        package_price: packagePrice,
        gst_percent: gstPercent,
        display_order: Number(displayOrder || 0),
        is_published: isPublished,
        includes,
        book_ids: selectedBookIds,
        new_books: queuedNewBooks.map((nb) => ({
          title: nb.title,
          slug: nb.slug,
          class_label: nb.class_label,
          digital_price: nb.digital_price,
          hardcopy_price: nb.hardcopy_price,
          cover_image: nb.cover_image,
          pdf_key: nb.pdf_key,
          is_published: nb.is_published,
        })),
      };

      if (editingId) {
        await apiClient.patch(`/api/admin/books/packages/${editingId}/`, payload);
        onSuccess('Book package updated.');
      } else {
        await apiClient.post('/api/admin/books/packages/', payload);
        onSuccess('Book package created.');
      }
      resetForm();
      await Promise.all([fetchPackages(), onRefreshBooks()]);
    } catch (err) {
      onError(errMsg(err, 'Failed to save package.'));
    } finally {
      setSaving(false);
    }
  };

  const handleDeletePackage = async (pkg: AdminPackageRecord) => {
    try {
      await apiClient.delete(`/api/admin/books/packages/${pkg.id}/`);
      onSuccess('Package deleted.');
      if (editingId === pkg.id) resetForm();
      fetchPackages();
    } catch (err) {
      onError(errMsg(err, 'Could not delete package (unpublish instead if it has orders).'));
    }
  };

  return (
    <div className="space-y-8">
      {/* Existing Packages List */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold text-white flex items-center gap-2">
            <Package className="w-4 h-4 text-amber-400" /> Existing Packages ({packages.length})
          </h2>
          {editingId && (
            <button type="button" onClick={resetForm} className={ghostBtn}>
              <Plus className="w-4 h-4" /> Create New Package
            </button>
          )}
        </div>

        {loading ? (
          <div className="py-6 text-center text-xs text-slate-400">
            <Loader2 className="w-5 h-5 animate-spin mx-auto mb-2 text-indigo-400" /> Loading packages...
          </div>
        ) : packages.length === 0 ? (
          <p className="text-xs text-slate-400">No book packages created yet. Use the form below to create your first bundle.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {packages.map((pkg) => (
              <div
                key={pkg.id}
                className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="text-xs font-bold text-white truncate">{pkg.title}</div>
                  <div className="text-[11px] text-slate-400">
                    ₹{pkg.package_price} · {pkg.books.length} books · {pkg.is_published ? 'Published' : 'Draft'}
                  </div>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    onClick={() => loadForEdit(pkg)}
                    className="p-1.5 rounded-lg text-slate-300 hover:bg-slate-800"
                    title="Edit package"
                  >
                    <Edit3 className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeletePackage(pkg)}
                    className="p-1.5 rounded-lg text-rose-400 hover:bg-rose-950/40"
                    title="Delete package"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Split Layout: Left Form + Right Live Preview */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        <form
          onSubmit={handleSavePackage}
          className="xl:col-span-7 rounded-2xl border border-slate-800 bg-slate-900/50 p-6 space-y-5"
        >
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <h3 className="text-base font-bold text-white">
              {editingId ? 'Edit Book Package' : 'Create Book Package'}
            </h3>
            <Toggle checked={isPublished} onChange={setIsPublished} label="Published" />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label="Package Title *">
              <input
                type="text"
                value={title}
                onChange={(e) => {
                  const val = e.target.value;
                  setTitle(val);
                  if (!editingId) setSlug(slugify(val));
                }}
                placeholder="Class 10 Complete Maths Bundle"
                className={inputClass}
              />
            </Field>
            <Field label="URL Slug *">
              <input
                type="text"
                value={slug}
                onChange={(e) => setSlug(slugify(e.target.value))}
                placeholder="class-10-complete-maths-bundle"
                className={inputClass}
              />
            </Field>
          </div>

          <Field label="Description">
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Everything needed for Class 10 Board & Olympiad mastery."
              className={inputClass}
            />
          </Field>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Field label="Package Price (₹) *">
              <input
                type="number"
                step="0.01"
                value={packagePrice}
                onChange={(e) => setPackagePrice(e.target.value)}
                className={inputClass}
              />
            </Field>
            <Field label="GST %">
              <input
                type="number"
                step="0.01"
                value={gstPercent}
                onChange={(e) => setGstPercent(e.target.value)}
                className={inputClass}
              />
            </Field>
            <Field label="Display Order">
              <input
                type="number"
                value={displayOrder}
                onChange={(e) => setDisplayOrder(e.target.value)}
                className={inputClass}
              />
            </Field>
          </div>

          {/* Package Cover R2 Presigned Upload */}
          <div className="space-y-2">
            <label className="text-xs font-semibold text-slate-300 block">Package Cover Image (R2)</label>
            <div className="flex items-center gap-3 flex-wrap">
              <label className={`${ghostBtn} cursor-pointer`}>
                {uploadingCover ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />}
                <span>{uploadingCover ? 'Uploading...' : 'Upload Cover'}</span>
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  className="hidden"
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    if (!file) return;
                    setUploadingCover(true);
                    try {
                      const res = await uploadViaPresign(file, 'IMAGE');
                      const publicUrl = typeof res.public_url === 'string' ? res.public_url.trim() : '';
                      if (!publicUrl || !publicUrl.startsWith('http')) {
                        setCoverKey(res.key);
                        setCoverPreviewUrl('');
                        onError('Cover uploaded, but public URL is missing or invalid.');
                        return;
                      }
                      setCoverKey(publicUrl);
                      setCoverPreviewUrl(publicUrl);
                      onSuccess('Package cover uploaded to R2.');
                    } catch (err) {
                      onError(errMsg(err, 'Cover upload failed.'));
                    } finally {
                      setUploadingCover(false);
                    }
                  }}
                />
              </label>
              {coverKey && (
                <button
                  type="button"
                  onClick={() => {
                    setCoverKey('');
                    setCoverPreviewUrl('');
                  }}
                  className="text-xs text-rose-400 hover:underline"
                >
                  Remove Cover
                </button>
              )}
            </div>
          </div>

          {/* Includes List */}
          <div className="space-y-2">
            <label className="text-xs font-semibold text-slate-300 block">Package Includes Bullets</label>
            <div className="flex gap-2">
              <input
                type="text"
                value={newIncludeText}
                onChange={(e) => setNewIncludeText(e.target.value)}
                placeholder="e.g. 10 Years Solved Board PYQs"
                className={inputClass}
              />
              <button
                type="button"
                onClick={() => {
                  if (!newIncludeText.trim()) return;
                  setIncludes((prev) => [...prev, newIncludeText.trim()]);
                  setNewIncludeText('');
                }}
                className={ghostBtn}
              >
                Add
              </button>
            </div>
            <div className="flex flex-wrap gap-2 pt-1">
              {includes.map((inc, idx) => (
                <span
                  key={idx}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200"
                >
                  {inc}
                  <button
                    type="button"
                    onClick={() => setIncludes((prev) => prev.filter((_, i) => i !== idx))}
                    className="text-slate-400 hover:text-rose-400"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
          </div>

          {/* Book Picker */}
          <div className="space-y-3 pt-2 border-t border-slate-800">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-slate-300">
                Included Books ({previewBooks.length})
              </label>
              <button
                type="button"
                onClick={() => setShowInlineBook((v) => !v)}
                className="text-xs font-bold text-amber-400 hover:text-amber-300 inline-flex items-center gap-1"
              >
                <Plus className="w-3.5 h-3.5" /> Add New Book Inline
              </button>
            </div>

            {selectedBookObjects.length > 0 && (
              <div className="space-y-1.5">
                {selectedBookObjects.map((b, idx) => (
                  <div
                    key={b.id}
                    className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs"
                  >
                    <span className="text-white font-medium truncate">
                      {idx + 1}. {b.title} <span className="text-slate-400">(₹{b.digital_price})</span>
                    </span>
                    <div className="flex items-center gap-1 shrink-0">
                      <button type="button" onClick={() => moveBook(idx, -1)} className="p-1 text-slate-400 hover:text-white">
                        <ArrowUp className="w-3.5 h-3.5" />
                      </button>
                      <button type="button" onClick={() => moveBook(idx, 1)} className="p-1 text-slate-400 hover:text-white">
                        <ArrowDown className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setSelectedBookIds((prev) => prev.filter((id) => id !== b.id))}
                        className="p-1 text-rose-400 hover:text-rose-300"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {queuedNewBooks.length > 0 && (
              <div className="space-y-1.5">
                {queuedNewBooks.map((nb) => (
                  <div
                    key={nb.tempId}
                    className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs"
                  >
                    <span className="text-amber-200 font-medium truncate">
                      [New] {nb.title} · {nb.class_label} (₹{nb.digital_price})
                    </span>
                    <button
                      type="button"
                      onClick={() => setQueuedNewBooks((prev) => prev.filter((x) => x.tempId !== nb.tempId))}
                      className="text-rose-400 hover:text-rose-300"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* Existing Book Search & Add */}
            <div className="space-y-2">
              <input
                type="text"
                value={bookSearch}
                onChange={(e) => setBookSearch(e.target.value)}
                placeholder="Search existing books to add..."
                className={inputClass}
              />
              <div className="max-h-36 overflow-y-auto space-y-1 rounded-xl border border-slate-800 bg-slate-950/60 p-2">
                {filteredPickerBooks.slice(0, 20).map((b) => (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => setSelectedBookIds((prev) => [...prev, b.id])}
                    className="w-full text-left px-2.5 py-1.5 rounded-lg hover:bg-slate-800/80 text-xs text-slate-200 flex items-center justify-between"
                  >
                    <span className="truncate">{b.title}</span>
                    <span className="text-[11px] text-indigo-400 shrink-0 ml-2">+ Add (₹{b.digital_price})</span>
                  </button>
                ))}
              </div>
            </div>

            {/* Inline Add-New-Book Subform */}
            {showInlineBook && (
              <div className="p-4 rounded-xl bg-slate-950 border border-amber-500/30 space-y-3">
                <div className="text-xs font-bold text-amber-300">Create New Book Inside Package</div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <input
                    type="text"
                    value={nbTitle}
                    onChange={(e) => {
                      setNbTitle(e.target.value);
                      setNbSlug(slugify(e.target.value));
                    }}
                    placeholder="Book Title *"
                    className={inputClass}
                  />
                  <input
                    type="text"
                    value={nbSlug}
                    onChange={(e) => setNbSlug(slugify(e.target.value))}
                    placeholder="Book Slug *"
                    className={inputClass}
                  />
                  <input
                    type="text"
                    value={nbClassLabel}
                    onChange={(e) => setNbClassLabel(e.target.value)}
                    placeholder="Class Label (e.g. Class 10th)"
                    className={inputClass}
                  />
                  <input
                    type="number"
                    step="0.01"
                    value={nbDigitalPrice}
                    onChange={(e) => setNbDigitalPrice(e.target.value)}
                    placeholder="Digital Price (₹)"
                    className={inputClass}
                  />
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  <label className={`${ghostBtn} cursor-pointer text-xs`}>
                    {uploadingNbCover ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
                    <span>{nbCoverUrl ? 'Cover Uploaded' : 'Upload Book Cover'}</span>
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      className="hidden"
                      onChange={async (e) => {
                        const file = e.target.files?.[0];
                        if (!file) return;
                        setUploadingNbCover(true);
                        try {
                          const res = await uploadViaPresign(file, 'IMAGE');
                          setNbCoverUrl(res.public_url || res.key);
                        } catch (err) {
                          onError(errMsg(err, 'Book cover upload failed.'));
                        } finally {
                          setUploadingNbCover(false);
                        }
                      }}
                    />
                  </label>

                  <label className={`${ghostBtn} cursor-pointer text-xs`}>
                    {uploadingNbPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                    <span>{nbPdfKey ? 'Private PDF Attached' : 'Upload Book PDF'}</span>
                    <input
                      type="file"
                      accept="application/pdf"
                      className="hidden"
                      onChange={async (e) => {
                        const file = e.target.files?.[0];
                        if (!file) return;
                        setUploadingNbPdf(true);
                        try {
                          const res = await uploadViaPresign(file, 'PDF');
                          setNbPdfKey(res.key);
                        } catch (err) {
                          onError(errMsg(err, 'Book PDF upload failed.'));
                        } finally {
                          setUploadingNbPdf(false);
                        }
                      }}
                    />
                  </label>

                  <button type="button" onClick={handleQueueInlineBook} className={primaryBtn}>
                    Queue Book in Package
                  </button>
                </div>
              </div>
            )}
          </div>

          <div className="pt-2 flex items-center gap-3">
            <button type="submit" disabled={saving} className={primaryBtn}>
              {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle2 className="w-4 h-4" />}
              <span>{editingId ? 'Save Package Changes' : 'Create Package'}</span>
            </button>
          </div>
        </form>

        {/* Right Column: LIVE PREVIEW */}
        <div className="xl:col-span-5 rounded-2xl border border-slate-800 bg-[#070B14] p-5 space-y-4 sticky top-6">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <span className="text-xs font-bold uppercase tracking-wider text-amber-400 flex items-center gap-1.5">
              <Eye className="w-4 h-4" /> Live Store Preview
            </span>
            <div className="flex items-center gap-1 bg-slate-900 p-1 rounded-lg border border-slate-800 text-[11px]">
              <button
                type="button"
                onClick={() => setPreviewMode('card')}
                className={`px-2.5 py-1 rounded-md font-bold ${previewMode === 'card' ? 'bg-amber-400 text-slate-950' : 'text-slate-400'}`}
              >
                Store Card
              </button>
              <button
                type="button"
                onClick={() => setPreviewMode('detail')}
                className={`px-2.5 py-1 rounded-md font-bold ${previewMode === 'detail' ? 'bg-amber-400 text-slate-950' : 'text-slate-400'}`}
              >
                Detail Page
              </button>
            </div>
          </div>

          {previewMode === 'card' ? (
            <div className="rounded-3xl bg-[#0B1120] border border-slate-800 overflow-hidden max-w-[340px] mx-auto shadow-xl">
              <div className="relative h-44 bg-slate-900">
                {coverPreviewUrl ? (
                  <Image src={coverPreviewUrl} alt={title || 'Package preview'} fill unoptimized className="object-cover" />
                ) : (
                  <div className="w-full h-full flex flex-col items-center justify-center bg-gradient-to-br from-indigo-950 to-slate-900 text-amber-400">
                    <Package className="w-10 h-10 mb-1" />
                    <span className="text-xs text-slate-300 font-bold">{previewBooks.length} Books Bundle</span>
                  </div>
                )}
                {livePricing.savingsPercent > 0 && (
                  <span className="absolute top-3 right-3 px-2.5 py-1 rounded-full text-[11px] font-black bg-emerald-500 text-slate-950">
                    {livePricing.savingsPercent}% OFF
                  </span>
                )}
              </div>
              <div className="p-5 space-y-3">
                <h4 className="text-base font-extrabold text-white">{title || 'Untitled Book Package'}</h4>
                <ul className="space-y-1">
                  {includes.slice(0, 3).map((inc, idx) => (
                    <li key={idx} className="flex items-start gap-1.5 text-[11px] text-slate-300">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                      <span>{inc}</span>
                    </li>
                  ))}
                </ul>
                <div className="pt-3 border-t border-slate-800 flex items-baseline gap-2">
                  <span className="text-xl font-black text-white">₹{livePricing.pkgPrice}</span>
                  {livePricing.originalTotal > livePricing.pkgPrice && (
                    <span className="text-xs text-slate-500 line-through">₹{livePricing.originalTotal}</span>
                  )}
                  <span className="text-[10px] text-slate-400 ml-auto">{previewBooks.length} Books</span>
                </div>
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="space-y-1.5">
                <span className="inline-block px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/10 text-amber-300 border border-amber-500/30">
                  {previewBooks.length} Books Bundle
                </span>
                <h4 className="text-lg font-black text-white">{title || 'Untitled Book Package'}</h4>
                <p className="text-xs text-slate-400">{description || 'Package description appears here.'}</p>
              </div>
              <div className="p-3.5 rounded-2xl bg-slate-900 border border-slate-800 flex items-baseline gap-2">
                <span className="text-2xl font-black text-white">₹{livePricing.pkgPrice}</span>
                {livePricing.originalTotal > livePricing.pkgPrice && (
                  <span className="text-xs text-slate-500 line-through">₹{livePricing.originalTotal}</span>
                )}
                {livePricing.savingsPercent > 0 && (
                  <span className="text-xs font-bold text-emerald-400 ml-auto">Save {livePricing.savingsPercent}%</span>
                )}
              </div>
              <div className="space-y-2">
                <div className="text-[11px] font-bold uppercase text-slate-400">Included Books</div>
                {previewBooks.length === 0 ? (
                  <p className="text-xs text-slate-500">Select or add books on the left to preview them here.</p>
                ) : (
                  <div className="space-y-1.5 max-h-48 overflow-y-auto">
                    {previewBooks.map((b) => (
                      <div key={b.key} className="p-2.5 rounded-xl bg-slate-900/80 border border-slate-800 flex items-center gap-2.5">
                        <BookOpen className="w-4 h-4 text-indigo-400 shrink-0" />
                        <span className="text-xs text-white font-semibold truncate flex-1">{b.title}</span>
                        <span className="text-[11px] text-slate-400">₹{b.digital_price}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
