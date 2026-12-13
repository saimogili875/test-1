'use client';

import React, { useEffect, useState, useCallback } from 'react';
import Image from 'next/image';
import { useObjectUrl } from '@/lib/use-object-url';
import { 
  BookOpen, 
  Plus, 
  Edit3, 
  Upload, 
  FileText, 
  CheckCircle2, 
  X, 
  Loader2, 
  RefreshCw,
  Trash2,
  AlertTriangle
} from 'lucide-react';
import { 
  PageHeader, 
  Notice, 
  useNotice, 
  Field, 
  Toggle, 
  Pill, 
  primaryBtn, 
  ghostBtn, 
  inputClass, 
  errMsg 
} from '@/components/admin/ui';
import { apiClient, ApiError } from '@/lib/api-client';
import { AdminBookPackagesPanel } from '@/components/admin/books/AdminBookPackagesPanel';
import { AdminHomeBooksPanel } from '@/components/admin/books/AdminHomeBooksPanel';

interface BookProductAdmin {
  id: number;
  slug: string;
  title: string;
  subtitle: string;
  description: string;
  cover_image: string;
  has_cover?: boolean;
  class_label: string;
  academic_classes?: string[];
  digital_price: number | string;
  hardcopy_price: number | string;
  gst_percent: number | string;
  pdf_key: string;
  has_pdf?: boolean;
  is_published: boolean;
  display_order: number;
  stock_hardcopy: number | null;
  highlights: string[];
  badge: string;
  created_at: string;
  updated_at: string;
}

interface StorageStatus {
  credentials_set: boolean;
  private_bucket: {
    bucket_name: string;
    configured: boolean;
    reachable: boolean;
    error?: string | null;
  };
  public_bucket: {
    bucket_name: string;
    configured: boolean;
    reachable: boolean;
    public_url?: string;
    public_url_configured?: boolean;
    error?: string | null;
  };
  all_healthy: boolean;
  message?: string;
}

function BookThumbnail({ src, title }: { src?: string; title: string }) {
  const [hasError, setHasError] = useState(false);
  if (!src || hasError) {
    return <BookOpen className="w-5 h-5 text-slate-600" />;
  }
  return (
    <Image
      src={src}
      alt={title}
      fill
      unoptimized
      className="object-cover"
      sizes="48px"
      onError={() => setHasError(true)}
    />
  );
}

export default function AdminBooksPage() {
  const { notice, success, error, clear } = useNotice();
  const [activeTab, setActiveTab] = useState<'books' | 'packages' | 'home-books'>('books');
  const [books, setBooks] = useState<BookProductAdmin[]>([]);
  const [loading, setLoading] = useState(true);

  // Edit/Create Modal state
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingBook, setEditingBook] = useState<BookProductAdmin | null>(null);
  const [saving, setSaving] = useState(false);

  // Form fields
  const [formSlug, setFormSlug] = useState('');
  const [formTitle, setFormTitle] = useState('');
  const [formSubtitle, setFormSubtitle] = useState('');
  const [formClassLabel, setFormClassLabel] = useState('Class 10th');
  const [classOptions, setClassOptions] = useState<Array<{ id: string; name: string; slug: string }>>([]);
  const [formAcademicClasses, setFormAcademicClasses] = useState<string[]>([]);
  const [formDigitalPrice, setFormDigitalPrice] = useState('299.00');
  const [formHardcopyPrice, setFormHardcopyPrice] = useState('399.00');
  const [formGstPercent, setFormGstPercent] = useState('18.00');
  const [formBadge, setFormBadge] = useState('Bestseller');
  const [formStock, setFormStock] = useState('');
  const [formOrder, setFormOrder] = useState('0');
  const [formIsPublished, setFormIsPublished] = useState(true);
  const [formHighlightsText, setFormHighlightsText] = useState('');

  // Independent Modal File States
  const [modalCoverFile, setModalCoverFile] = useState<File | null>(null);
  const [modalPdfFile, setModalPdfFile] = useState<File | null>(null);
  const [modalAutoCoverFromPdf, setModalAutoCoverFromPdf] = useState(false);
  const [modalCoverPreview, setModalCoverPreview] = useState<string | null>(null);
  const localCoverPreview = useObjectUrl(modalCoverFile);
  const activeCoverPreview = localCoverPreview || modalCoverPreview;
  const [removeCoverFlag, setRemoveCoverFlag] = useState(false);
  const [removePdfFlag, setRemovePdfFlag] = useState(false);

  // Media upload state for table
  const [uploadingCoverId, setUploadingCoverId] = useState<number | null>(null);
  const [uploadingPdfId, setUploadingPdfId] = useState<number | null>(null);
  const [unpublishCandidate, setUnpublishCandidate] = useState<BookProductAdmin | null>(null);
  const [storageStatus, setStorageStatus] = useState<StorageStatus | null>(null);

  const fetchBooks = useCallback(async () => {
    try {
      setLoading(true);
      const data = await apiClient.get<BookProductAdmin[] | { results: BookProductAdmin[] }>('/api/admin/books/products/');
      const items = Array.isArray(data) ? data : (data.results || []);
      setBooks(items);
    } catch (err) {
      error(errMsg(err, 'Failed to load books catalog.'));
    } finally {
      setLoading(false);
    }
  }, [error]);

  useEffect(() => {
    fetchBooks();
    apiClient.get<Array<{ id: string; name: string; slug: string }> | { results: Array<{ id: string; name: string; slug: string }> }>('/api/admin-panel/classes/')
      .then((res) => {
        const items = Array.isArray(res) ? res : (res?.results || []);
        setClassOptions(items);
      })
      .catch(() => setClassOptions([]));
    apiClient.get<StorageStatus>('/api/admin/storage-status/')
      .then((data) => setStorageStatus(data))
      .catch(() => {
        setStorageStatus({
          credentials_set: false,
          private_bucket: { bucket_name: '', configured: false, reachable: false },
          public_bucket: { bucket_name: '', configured: false, reachable: false },
          all_healthy: false,
          message: 'Unable to verify Cloudflare R2 storage status.'
        });
      });
  }, [fetchBooks]);

  const openCreateModal = () => {
    setEditingBook(null);
    setFormSlug('');
    setFormTitle('');
    setFormSubtitle('');
    setFormClassLabel('Class 10th');
    setFormAcademicClasses([]);
    setFormDigitalPrice('299.00');
    setFormHardcopyPrice('399.00');
    setFormGstPercent('18.00');
    setFormBadge('');
    setFormStock('');
    setFormOrder('0');
    setFormIsPublished(true);
    setFormHighlightsText('');
    setModalCoverFile(null);
    setModalPdfFile(null);
    setModalAutoCoverFromPdf(false);
    setModalCoverPreview(null);
    setRemoveCoverFlag(false);
    setRemovePdfFlag(false);
    setIsModalOpen(true);
  };

  const openEditModal = (book: BookProductAdmin) => {
    setEditingBook(book);
    setFormSlug(book.slug);
    setFormTitle(book.title);
    setFormSubtitle(book.subtitle || '');
    setFormClassLabel(book.class_label || 'Class 10th');
    setFormAcademicClasses(book.academic_classes || []);
    setFormDigitalPrice(String(book.digital_price ?? ''));
    setFormHardcopyPrice(String(book.hardcopy_price ?? ''));
    setFormGstPercent(String(book.gst_percent || '18.00'));
    setFormBadge(book.badge || '');
    setFormStock(book.stock_hardcopy !== null ? String(book.stock_hardcopy) : '');
    setFormOrder(String(book.display_order || '0'));
    setFormIsPublished(book.is_published);
    setFormHighlightsText((book.highlights || []).join('\n'));
    setModalCoverFile(null);
    setModalPdfFile(null);
    setModalAutoCoverFromPdf(false);
    setModalCoverPreview(book.cover_image || null);
    setRemoveCoverFlag(false);
    setRemovePdfFlag(false);
    setIsModalOpen(true);
  };

  const handleSaveBook = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formTitle.trim()) {
      error('Title is required.');
      return;
    }

    const payload = {
      slug: formSlug.trim() || formTitle.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, ''),
      title: formTitle.trim(),
      subtitle: formSubtitle.trim(),
      class_label: formClassLabel.trim(),
      academic_classes: formAcademicClasses,
      digital_price: parseFloat(formDigitalPrice) || 0,
      hardcopy_price: parseFloat(formHardcopyPrice) || 0,
      gst_percent: parseFloat(formGstPercent) || 18.0,
      badge: formBadge.trim(),
      stock_hardcopy: formStock.trim() ? parseInt(formStock, 10) : null,
      display_order: parseInt(formOrder, 10) || 0,
      is_published: formIsPublished,
      highlights: formHighlightsText.split('\n').map((s) => s.trim()).filter(Boolean),
    };

    setSaving(true);
    let targetBookId: number | null = null;
    let savedTitle = payload.title;

    try {
      if (editingBook) {
        targetBookId = editingBook.id;
        await apiClient.patch(`/api/admin/books/products/${targetBookId}/`, payload);
      } else {
        const created = await apiClient.post<BookProductAdmin>('/api/admin/books/products/', payload);
        targetBookId = created.id;
        savedTitle = created.title;
      }
    } catch (err) {
      setSaving(false);
      error(errMsg(err, 'Failed to save book record.'));
      return;
    }

    // Process file attachments independently
    if (targetBookId) {
      // 1. Process removals if requested on existing book
      if (editingBook && removeCoverFlag && !modalCoverFile) {
        try {
          await apiClient.delete(`/api/admin/books/products/${targetBookId}/remove-cover/`);
        } catch (err) {
          error(errMsg(err, 'Cover removal failed.'));
        }
      }
      if (editingBook && removePdfFlag && !modalPdfFile) {
        try {
          await apiClient.delete(`/api/admin/books/products/${targetBookId}/remove-pdf/`);
        } catch (err) {
          error(errMsg(err, 'PDF removal failed.'));
        }
      }

      // 2. Upload cover if selected
      if (modalCoverFile) {
        try {
          const coverFormData = new FormData();
          coverFormData.append('cover', modalCoverFile);
          await apiClient.post(`/api/admin/books/products/${targetBookId}/upload-cover/`, coverFormData);
        } catch (err) {
          error(`Book created, but cover upload failed: ${errMsg(err, 'Failed to upload cover')}. You can retry using the Cover button in the table.`);
        }
      }

      // 3. Upload PDF if selected
      if (modalPdfFile) {
        try {
          const pdfFormData = new FormData();
          pdfFormData.append('pdf', modalPdfFile);
          if (modalAutoCoverFromPdf) {
            pdfFormData.append('auto_cover', 'true');
          }
          await apiClient.post(`/api/admin/books/products/${targetBookId}/upload-pdf/`, pdfFormData);
        } catch (err) {
          error(`Book created, but PDF upload failed: ${errMsg(err, 'Failed to upload PDF')}. You can retry using the PDF button in the table.`);
        }
      }

      success(`Successfully saved "${savedTitle}".`);
    }

    setSaving(false);
    setIsModalOpen(false);
    fetchBooks();
  };

  const handleTogglePublish = async (book: BookProductAdmin) => {
    try {
      await apiClient.patch(`/api/admin/books/products/${book.id}/`, {
        is_published: !book.is_published,
      });
      success(`"${book.title}" is now ${!book.is_published ? 'Published' : 'Hidden'}.`);
      setBooks((prev) =>
        prev.map((b) => (b.id === book.id ? { ...b, is_published: !b.is_published } : b))
      );
    } catch (err) {
      error(errMsg(err, 'Failed to update publication status.'));
    }
  };

  const handleCoverUpload = async (bookId: number, file: File) => {
    const formData = new FormData();
    formData.append('cover', file);
    setUploadingCoverId(bookId);
    try {
      await apiClient.post<{ message: string }>(`/api/admin/books/products/${bookId}/upload-cover/`, formData);
      success('Cover image uploaded successfully!');
      fetchBooks();
    } catch (err) {
      error(errMsg(err, 'Failed to upload cover image.'));
    } finally {
      setUploadingCoverId(null);
    }
  };

  const handlePdfUpload = async (bookId: number, file: File) => {
    const formData = new FormData();
    formData.append('pdf', file);
    // Never auto-overwrite existing cover on standalone PDF upload
    setUploadingPdfId(bookId);
    try {
      await apiClient.post<{ message: string }>(`/api/admin/books/products/${bookId}/upload-pdf/`, formData);
      success('Private PDF uploaded to secure cloud storage!');
      fetchBooks();
    } catch (err) {
      error(errMsg(err, 'Failed to upload PDF.'));
    } finally {
      setUploadingPdfId(null);
    }
  };

  const handleDeleteBook = async (book: BookProductAdmin) => {
    if (!confirm(`Are you sure you want to delete "${book.title}"?`)) return;
    try {
      await apiClient.delete(`/api/admin/books/products/${book.id}/`);
      success(`Deleted "${book.title}".`);
      setUnpublishCandidate(null);
      fetchBooks();
    } catch (err: unknown) {
      const msg = errMsg(err, 'Failed to delete book.');
      error(msg);
      if (
        (err instanceof ApiError && (err.data as { action?: string })?.action === 'unpublish') ||
        msg.toLowerCase().includes('unpublish') ||
        msg.toLowerCase().includes('order')
      ) {
        setUnpublishCandidate(book);
      }
    }
  };

  return (
    <div className="space-y-6">
      <Notice notice={notice} onClose={clear} />

      {storageStatus && !storageStatus.all_healthy && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-2xl border border-amber-800/70 bg-amber-950/50 p-4 text-amber-200 text-sm shadow-lg">
          <div className="flex items-center gap-3">
            <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0" />
            <div>
              <p className="font-semibold text-white">Cloudflare R2 Storage Warning</p>
              <p className="text-xs text-amber-300/90">
                {storageStatus.message || 'File storage (R2) is not fully configured or buckets are unreachable. Add or verify R2_* environment variables.'}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0 text-xs font-mono text-amber-300/80 bg-amber-900/40 px-3 py-1.5 rounded-xl border border-amber-700/50">
            <span>Private PDF Bucket: <strong className={storageStatus.private_bucket?.reachable ? "text-emerald-400" : "text-rose-400"}>{storageStatus.private_bucket?.reachable ? "REACHABLE" : "OFFLINE"}</strong></span>
            <span>•</span>
            <span>Public Image Bucket: <strong className={storageStatus.public_bucket?.reachable ? "text-emerald-400" : "text-rose-400"}>{storageStatus.public_bucket?.reachable ? "REACHABLE" : "OFFLINE"}</strong></span>
          </div>
        </div>
      )}

      {unpublishCandidate && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-2xl border border-amber-800/60 bg-amber-950/40 p-4 text-amber-200 text-sm shadow-lg">
          <div className="flex items-center gap-3">
            <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0" />
            <div>
              <p className="font-semibold text-white">Cannot delete &quot;{unpublishCandidate.title}&quot;</p>
              <p className="text-xs text-amber-300/80">This book has existing student orders. You can hide/unpublish it from the store catalog instead.</p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={async () => {
                await handleTogglePublish(unpublishCandidate);
                setUnpublishCandidate(null);
              }}
              className="px-3.5 py-1.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs transition-colors"
            >
              {unpublishCandidate.is_published ? 'Unpublish Book' : 'Publish Book'}
            </button>
            <button
              type="button"
              onClick={() => setUnpublishCandidate(null)}
              className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      <PageHeader
        icon={BookOpen}
        title="Books & Publications Catalog"
        description="Manage official books, digital PDFs, physical stock, prices and Cloudflare R2 files."
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={fetchBooks}
              disabled={loading}
              className={ghostBtn}
            >
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} /> Refresh
            </button>
            <button
              type="button"
              onClick={openCreateModal}
              className={primaryBtn}
            >
              <Plus className="w-4 h-4" /> Add New Book
            </button>
          </div>
        }
      />

      {/* Tabs: Books vs Book Packages */}
      <div className="flex items-center gap-2 border-b border-slate-800 pb-3">
        <button
          type="button"
          onClick={() => setActiveTab('books')}
          className={`px-4 py-2 rounded-xl text-xs font-bold transition-colors ${
            activeTab === 'books'
              ? 'bg-indigo-600 text-white'
              : 'bg-slate-900 text-slate-400 hover:text-white border border-slate-800'
          }`}
        >
          Individual Books ({books.length})
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('packages')}
          className={`px-4 py-2 rounded-xl text-xs font-bold transition-colors ${
            activeTab === 'packages'
              ? 'bg-amber-400 text-slate-950'
              : 'bg-slate-900 text-slate-400 hover:text-white border border-slate-800'
          }`}
        >
          Book Packages
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('home-books')}
          className={`px-4 py-2 rounded-xl text-xs font-bold transition-colors ${
            activeTab === 'home-books'
              ? 'bg-emerald-400 text-slate-950'
              : 'bg-slate-900 text-slate-400 hover:text-white border border-slate-800'
          }`}
        >
          Home Books
        </button>
      </div>

      {activeTab === 'packages' ? (
        <AdminBookPackagesPanel
          existingBooks={books}
          onRefreshBooks={fetchBooks}
          onSuccess={success}
          onError={error}
        />
      ) : activeTab === 'home-books' ? (
        <AdminHomeBooksPanel
          onSuccess={success}
          onError={error}
        />
      ) : (
      <>
      {/* Books Table */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/50 overflow-hidden shadow-sm">
        {loading && books.length === 0 ? (
          <div className="p-12 text-center text-slate-400">
            <Loader2 className="w-8 h-8 animate-spin mx-auto text-indigo-500 mb-3" />
            <p className="text-sm">Loading publications...</p>
          </div>
        ) : books.length === 0 ? (
          <div className="p-12 text-center text-slate-400 space-y-3">
            <BookOpen className="w-12 h-12 mx-auto text-slate-600" />
            <h3 className="text-base font-bold text-white">No books in catalog</h3>
            <p className="text-xs max-w-sm mx-auto">Create a publication or run seed_books to populate the standard catalog.</p>
            <button type="button" onClick={openCreateModal} className={primaryBtn}>
              <Plus className="w-4 h-4" /> Create First Book
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="bg-slate-950/70 border-b border-slate-800 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="py-3.5 px-4">Book Details</th>
                  <th className="py-3.5 px-4">Class</th>
                  <th className="py-3.5 px-4">Digital Price</th>
                  <th className="py-3.5 px-4">Hardcopy Price</th>
                  <th className="py-3.5 px-4">Cloud PDF</th>
                  <th className="py-3.5 px-4 text-center">Status</th>
                  <th className="py-3.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {books.map((book) => (
                  <tr key={book.id} className="hover:bg-slate-800/30 transition-colors">
                    {/* Cover & Title */}
                    <td className="py-3.5 px-4">
                      <div className="flex items-center gap-3">
                        <div className="relative w-12 h-16 rounded-lg bg-slate-950 border border-slate-800 overflow-hidden shrink-0 flex items-center justify-center">
                          <BookThumbnail src={book.cover_image} title={book.title} />
                        </div>
                        <div>
                          <div className="font-bold text-white flex items-center gap-1.5 flex-wrap">
                            <span>{book.title}</span>
                            {book.badge && (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-amber-500/10 text-amber-300 border border-amber-500/20">
                                {book.badge}
                              </span>
                            )}
                            {book.has_cover ?? Boolean(book.cover_image) ? (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                                Cover set
                              </span>
                            ) : (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-slate-800 text-slate-400 border border-slate-700">
                                No cover
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-slate-500 font-mono mt-0.5">{book.slug}</div>
                        </div>
                      </div>
                    </td>

                    {/* Class */}
                    <td className="py-3.5 px-4 text-slate-300">
                      {book.class_label || '—'}
                    </td>

                    {/* Digital */}
                    <td className="py-3.5 px-4">
                      <div className="font-semibold text-white">₹{book.digital_price}</div>
                      <div className="text-[10px] text-slate-500">+{book.gst_percent}% GST</div>
                    </td>

                    {/* Hardcopy */}
                    <td className="py-3.5 px-4">
                      <div className="font-semibold text-white">₹{book.hardcopy_price}</div>
                      <div className="text-[10px] text-slate-500">
                        {book.stock_hardcopy !== null ? `${book.stock_hardcopy} in stock` : 'Unlimited print'}
                      </div>
                    </td>

                    {/* PDF Key */}
                    <td className="py-3.5 px-4">
                      {(book.has_pdf ?? Boolean(book.pdf_key)) ? (
                        <span className="inline-flex items-center gap-1 text-[11px] text-emerald-400 font-medium">
                          <CheckCircle2 className="w-3.5 h-3.5" /> PDF attached
                        </span>
                      ) : Number(book.digital_price) > 0 ? (
                        <span className="inline-flex items-center gap-1 text-[11px] text-rose-400 font-medium">
                          No PDF
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[11px] text-slate-400 font-medium">
                          PDF not needed
                        </span>
                      )}
                    </td>

                    {/* Published Toggle */}
                    <td className="py-3.5 px-4 text-center">
                      <button
                        type="button"
                        onClick={() => handleTogglePublish(book)}
                        className="inline-flex items-center gap-1.5 cursor-pointer"
                      >
                        <Pill tone={book.is_published ? 'green' : 'slate'}>
                          {book.is_published ? 'Published' : 'Draft'}
                        </Pill>
                      </button>
                    </td>

                    {/* Actions */}
                    <td className="py-3.5 px-4 text-right">
                      <div className="flex items-center justify-end gap-1.5 flex-wrap">
                        {/* Cover Upload */}
                        <label
                          title="Upload new cover image"
                          className="px-2.5 py-1.5 rounded-lg border border-slate-700 hover:bg-slate-800 text-slate-300 hover:text-white cursor-pointer transition-colors inline-flex items-center gap-1 text-xs"
                        >
                          <input
                            type="file"
                            accept="image/jpeg,image/png,image/webp"
                            className="hidden"
                            disabled={uploadingCoverId === book.id}
                            onChange={(e) => {
                              const file = e.target.files?.[0];
                              if (file) handleCoverUpload(book.id, file);
                            }}
                          />
                          {uploadingCoverId === book.id ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-400" />
                          ) : (
                            <Upload className="w-3.5 h-3.5" />
                          )}
                          <span>Cover</span>
                        </label>

                        {/* PDF Upload */}
                        <label
                          title="Upload PDF file"
                          className="px-2.5 py-1.5 rounded-lg border border-slate-700 hover:bg-slate-800 text-slate-300 hover:text-white cursor-pointer transition-colors inline-flex items-center gap-1 text-xs"
                        >
                          <input
                            type="file"
                            accept="application/pdf"
                            className="hidden"
                            disabled={uploadingPdfId === book.id}
                            onChange={(e) => {
                              const file = e.target.files?.[0];
                              if (file) handlePdfUpload(book.id, file);
                            }}
                          />
                          {uploadingPdfId === book.id ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-400" />
                          ) : (
                            <FileText className="w-3.5 h-3.5" />
                          )}
                          <span>PDF</span>
                        </label>

                        {/* Edit Details */}
                        <button
                          type="button"
                          onClick={() => openEditModal(book)}
                          title="Edit details"
                          className="px-2.5 py-1.5 rounded-lg border border-slate-700 hover:bg-slate-800 text-slate-300 hover:text-white transition-colors inline-flex items-center gap-1 text-xs"
                        >
                          <Edit3 className="w-3.5 h-3.5" />
                          <span>Edit</span>
                        </button>

                        {/* Delete Book */}
                        <button
                          type="button"
                          onClick={() => handleDeleteBook(book)}
                          title="Delete book"
                          className="p-1.5 rounded-lg border border-slate-700 hover:bg-rose-950/40 hover:border-rose-800/80 text-slate-400 hover:text-rose-400 transition-colors"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Edit / Create Book Modal */}
      {isModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm animate-in fade-in duration-200">
          <div className="bg-slate-900 border border-slate-800 rounded-3xl max-w-xl w-full max-h-[90vh] overflow-y-auto shadow-2xl p-6 space-y-6">
            <div className="flex items-center justify-between border-b border-slate-800 pb-4">
              <h2 className="text-base font-bold text-white flex items-center gap-2">
                <BookOpen className="w-5 h-5 text-indigo-400" />
                {editingBook ? `Edit "${editingBook.title}"` : 'Create New Publication'}
              </h2>
              <button
                type="button"
                onClick={() => setIsModalOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSaveBook} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Field label="Title *">
                  <input
                    type="text"
                    required
                    value={formTitle}
                    onChange={(e) => setFormTitle(e.target.value)}
                    placeholder="e.g. Advanced Question Bank"
                    className={inputClass}
                  />
                </Field>

                <Field label="URL Slug *">
                  <input
                    type="text"
                    value={formSlug}
                    onChange={(e) => setFormSlug(e.target.value)}
                    placeholder="e.g. adv-qb-10"
                    className={inputClass}
                  />
                </Field>
              </div>

              <Field label="Subtitle">
                <input
                  type="text"
                  value={formSubtitle}
                  onChange={(e) => setFormSubtitle(e.target.value)}
                  placeholder="e.g. Comprehensive Board & Foundation Mastery"
                  className={inputClass}
                />
              </Field>

              <div className="grid grid-cols-3 gap-3">
                <Field label="Class Label">
                  <input
                    type="text"
                    value={formClassLabel}
                    onChange={(e) => setFormClassLabel(e.target.value)}
                    placeholder="Class 10th"
                    className={inputClass}
                  />
                </Field>
                <Field label="Digital Price (₹)">
                  <input
                    type="number"
                    step="0.01"
                    value={formDigitalPrice}
                    onChange={(e) => setFormDigitalPrice(e.target.value)}
                    className={inputClass}
                  />
                </Field>
                <Field label="Hardcopy Price (₹)">
                  <input
                    type="number"
                    step="0.01"
                    value={formHardcopyPrice}
                    onChange={(e) => setFormHardcopyPrice(e.target.value)}
                    className={inputClass}
                  />
                </Field>
              </div>

              {classOptions.length > 0 && (
                <Field label="Classes (Optional — leave empty to show under All only)">
                  <div className="flex flex-wrap gap-2 p-2.5 rounded-lg bg-slate-950 border border-slate-800 max-h-28 overflow-y-auto">
                    {classOptions.map((cls) => {
                      const checked = formAcademicClasses.includes(cls.id);
                      return (
                        <label
                          key={cls.id}
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs cursor-pointer border transition-colors ${
                            checked
                              ? 'bg-indigo-600/20 border-indigo-500 text-indigo-200'
                              : 'bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-700'
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(e) =>
                              setFormAcademicClasses((prev) =>
                                e.target.checked
                                  ? [...prev, cls.id]
                                  : prev.filter((id) => id !== cls.id)
                              )
                            }
                            className="accent-indigo-500"
                          />
                          <span>{cls.name}</span>
                        </label>
                      );
                    })}
                  </div>
                </Field>
              )}

              <div className="grid grid-cols-3 gap-3">
                <Field label="GST (%)">
                  <input
                    type="number"
                    step="0.01"
                    value={formGstPercent}
                    onChange={(e) => setFormGstPercent(e.target.value)}
                    className={inputClass}
                  />
                </Field>
                <Field label="Badge (e.g. Bestseller)">
                  <input
                    type="text"
                    value={formBadge}
                    onChange={(e) => setFormBadge(e.target.value)}
                    placeholder="Bestseller"
                    className={inputClass}
                  />
                </Field>
                <Field label="Hardcopy Stock">
                  <input
                    type="number"
                    value={formStock}
                    onChange={(e) => setFormStock(e.target.value)}
                    placeholder="Blank = Unlimited"
                    className={inputClass}
                  />
                </Field>
              </div>

              <Field label="Key Highlights (one bullet point per line)">
                <textarea
                  rows={4}
                  value={formHighlightsText}
                  onChange={(e) => setFormHighlightsText(e.target.value)}
                  placeholder="1,200+ curated problems&#10;Step-by-step solutions by Ankit Sir&#10;10 years CBSE papers"
                  className={inputClass}
                />
              </Field>

              {/* Media Section: Cover Image & Book PDF (Independent) */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2 border-t border-slate-800">
                {/* Cover Image Section */}
                <div className="p-3.5 rounded-2xl bg-slate-950/60 border border-slate-800 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-200 flex items-center gap-1.5">
                      <Upload className="w-3.5 h-3.5 text-indigo-400" /> Cover Image
                    </span>
                    {(activeCoverPreview && !removeCoverFlag) && (
                      <span className="text-[10px] font-semibold text-emerald-400 bg-emerald-500/10 px-1.5 py-0.5 rounded border border-emerald-500/20">
                        Set
                      </span>
                    )}
                  </div>

                  {activeCoverPreview && !removeCoverFlag ? (
                    <div className="flex items-center gap-3">
                      <div className="w-14 h-20 rounded-lg overflow-hidden border border-slate-700 bg-slate-900 shrink-0">
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={activeCoverPreview}
                          alt="Cover preview"
                          className="w-full h-full object-cover"
                        />
                      </div>
                      <div className="space-y-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            setModalCoverFile(null);
                            setRemoveCoverFlag(true);
                            setModalCoverPreview(null);
                          }}
                          className="text-xs text-rose-400 hover:text-rose-300 font-semibold"
                        >
                          Remove Cover
                        </button>
                        <p className="text-[10px] text-slate-500">JPG, PNG, WebP up to 5MB.</p>
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-2">
                      <label className="block">
                        <span className="text-[11px] text-slate-400 block mb-1">
                          {modalCoverFile ? modalCoverFile.name : 'Upload custom cover image'}
                        </span>
                        <input
                          type="file"
                          accept="image/jpeg,image/png,image/webp"
                          onChange={(e) => {
                            const file = e.target.files?.[0];
                            if (file) {
                              setModalCoverFile(file);
                              setRemoveCoverFlag(false);
                            }
                          }}
                          className="text-xs text-slate-400 file:mr-2 file:py-1 file:px-2.5 file:rounded-lg file:border-0 file:text-xs file:font-semibold file:bg-indigo-600 file:text-white hover:file:bg-indigo-500 cursor-pointer"
                        />
                      </label>
                      <p className="text-[10px] text-slate-500">JPG, PNG, WebP up to 5MB.</p>
                    </div>
                  )}
                </div>

                {/* PDF Document Section */}
                <div className="p-3.5 rounded-2xl bg-slate-950/60 border border-slate-800 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-200 flex items-center gap-1.5">
                      <FileText className="w-3.5 h-3.5 text-indigo-400" /> Book PDF
                    </span>
                    {(editingBook?.pdf_key || modalPdfFile) && !removePdfFlag && (
                      <span className="text-[10px] font-semibold text-emerald-400 bg-emerald-500/10 px-1.5 py-0.5 rounded border border-emerald-500/20">
                        Attached
                      </span>
                    )}
                  </div>

                  <div className="space-y-2">
                    {(editingBook?.pdf_key && !removePdfFlag && !modalPdfFile) ? (
                      <div className="space-y-1.5">
                        <div className="text-[11px] text-emerald-400 font-medium flex items-center gap-1">
                          <CheckCircle2 className="w-3 h-3" /> Existing PDF attached
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            setModalPdfFile(null);
                            setRemovePdfFlag(true);
                          }}
                          className="text-xs text-rose-400 hover:text-rose-300 font-semibold"
                        >
                          Remove PDF
                        </button>
                      </div>
                    ) : (
                      <label className="block">
                        <span className="text-[11px] text-slate-400 block mb-1">
                          {modalPdfFile ? modalPdfFile.name : 'Select PDF file'}
                        </span>
                        <input
                          type="file"
                          accept="application/pdf"
                          onChange={(e) => {
                            const file = e.target.files?.[0];
                            if (file) {
                              setModalPdfFile(file);
                              setRemovePdfFlag(false);
                            }
                          }}
                          className="text-xs text-slate-400 file:mr-2 file:py-1 file:px-2.5 file:rounded-lg file:border-0 file:text-xs file:font-semibold file:bg-indigo-600 file:text-white hover:file:bg-indigo-500 cursor-pointer"
                        />
                      </label>
                    )}

                    <label className="flex items-start gap-2 pt-1 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={modalAutoCoverFromPdf}
                        onChange={(e) => setModalAutoCoverFromPdf(e.target.checked)}
                        className="mt-0.5 rounded border-slate-700 bg-slate-900 text-indigo-600 focus:ring-indigo-500"
                      />
                      <span className="text-[11px] text-slate-400 leading-tight">
                        Generate cover from page 1 of PDF (only if no cover is set)
                      </span>
                    </label>
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between pt-2 border-t border-slate-800">
                <div className="flex items-center gap-3">
                  <Toggle
                    checked={formIsPublished}
                    onChange={setFormIsPublished}
                    label="Published"
                  />
                  <span className="text-xs text-slate-300 font-medium">
                    {formIsPublished ? 'Published on Website' : 'Draft / Hidden'}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setIsModalOpen(false)}
                    className={ghostBtn}
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={saving}
                    className={primaryBtn}
                  >
                    {saving && <Loader2 className="w-4 h-4 animate-spin" />}
                    {editingBook ? 'Save Changes' : 'Create Book'}
                  </button>
                </div>
              </div>
            </form>
          </div>
        </div>
      )}
      </>
      )}
    </div>
  );
}
