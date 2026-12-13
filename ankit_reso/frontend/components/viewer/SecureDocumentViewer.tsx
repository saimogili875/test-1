'use client';

import React, { useState, useEffect, useRef, useCallback } from 'react';
import { apiClient, ApiError, buildApiUrl } from '@/lib/api-client';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import {
  ChevronLeft,
  ChevronRight,
  ZoomIn,
  ZoomOut,
  RotateCw,
  Maximize2,
  Minimize2,
  ShieldCheck,
  Lock,
  Loader2,
  FileText,
  PanelLeft,
  CheckCircle2,
  Maximize,
} from 'lucide-react';

interface PageItem {
  page_number: number;
  url: string;
}

interface ViewerMetaResponse {
  item_id: string;
  title: string;
  viewer_mode: 'STRONG';
  is_solution: boolean;
  total_pages: number;
  pages: PageItem[];
  watermark_user?: string;
}

interface SecureDocumentViewerProps {
  itemId: string;
  isSolution?: boolean;
  pagesUrl?: string;
  onClose?: () => void;
}

export const SecureDocumentViewer: React.FC<SecureDocumentViewerProps> = ({
  itemId,
  isSolution = false,
  pagesUrl,
  onClose,
}) => {
  const [meta, setMeta] = useState<ViewerMetaResponse | null>(null);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [pageInput, setPageInput] = useState<string>('1');
  const [zoomLevel, setZoomLevel] = useState<number>(100);
  const [rotation, setRotation] = useState<number>(0);
  const [showThumbnails, setShowThumbnails] = useState<boolean>(false);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [isCompleted, setIsCompleted] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const canvasHostRef = useRef<HTMLDivElement>(null);
  const watermarkRef = useRef<HTMLDivElement>(null);
  const storageKey = `secure_doc_page_${itemId}_${isSolution ? 'sol' : 'main'}`;
  const completedKey = `secure_doc_done_${itemId}_${isSolution ? 'sol' : 'main'}`;

  useEffect(() => {
    if (typeof window !== 'undefined') {
      setIsCompleted(localStorage.getItem(completedKey) === '1');
    }
  }, [completedKey]);

  // Load metadata & resume last page
  useEffect(() => {
    async function loadPages() {
      setIsLoading(true);
      setErrorMsg(null);
      try {
        const endpoint = pagesUrl
          ? pagesUrl.replace(/^\/api(?=\/)/, '')
          : `/course-content/items/${itemId}/pages/?solution=${isSolution ? '1' : '0'}`;
        const res = await apiClient.get<ViewerMetaResponse>(endpoint);
        setMeta(res);

        let initialPage = 1;
        if (typeof window !== 'undefined') {
          const saved = parseInt(localStorage.getItem(storageKey) || '1', 10);
          if (!Number.isNaN(saved) && saved >= 1 && saved <= (res.total_pages || res.pages.length || 1)) {
            initialPage = saved;
          }
        }
        setCurrentPage(initialPage);
        setPageInput(String(initialPage));
      } catch (err: unknown) {
        console.error('[SecureDocumentViewer] failed to load pages:', err);
        const msg = err instanceof ApiError ? err.message : 'Failed to load protected document.';
        setErrorMsg(msg);
      } finally {
        setIsLoading(false);
      }
    }
    loadPages();
  }, [itemId, isSolution, pagesUrl, storageKey]);

  const totalPages = meta?.total_pages || meta?.pages?.length || 1;
  const currentPageItem = meta?.pages?.find((p) => p.page_number === currentPage) || meta?.pages?.[0];

  const goToPage = useCallback(
    (page: number) => {
      const clamped = Math.max(1, Math.min(totalPages, page));
      setCurrentPage(clamped);
      setPageInput(String(clamped));
      if (typeof window !== 'undefined') {
        localStorage.setItem(storageKey, String(clamped));
      }
    },
    [totalPages, storageKey]
  );

  const handlePrevPage = useCallback(() => goToPage(currentPage - 1), [currentPage, goToPage]);
  const handleNextPage = useCallback(() => goToPage(currentPage + 1), [currentPage, goToPage]);

  const handleZoom = useCallback((delta: number) => {
    setZoomLevel((z) => Math.max(50, Math.min(220, z + delta)));
  }, []);

  const handleFitWidth = useCallback(() => {
    setZoomLevel(100);
    setRotation(0);
  }, []);

  const handleRotate = useCallback(() => {
    setRotation((r) => (r + 90) % 360);
  }, []);

  const handleToggleCompleted = () => {
    const next = !isCompleted;
    setIsCompleted(next);
    if (typeof window !== 'undefined') {
      localStorage.setItem(completedKey, next ? '1' : '0');
    }
  };

  // Keyboard shortcuts + Ctrl/Cmd+S/P block
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && ['s', 'p'].includes(e.key.toLowerCase())) {
        e.preventDefault();
        return;
      }
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return;

      if (e.key === 'ArrowLeft') handlePrevPage();
      else if (e.key === 'ArrowRight') handleNextPage();
      else if (e.key === '+' || e.key === '=') handleZoom(15);
      else if (e.key === '-') handleZoom(-15);
      else if (e.key.toLowerCase() === 'r') handleRotate();
      else if (e.key.toLowerCase() === 'f') setIsFullscreen((f) => !f);
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [handlePrevPage, handleNextPage, handleZoom, handleRotate]);

  // MutationObserver guard: re-apply watermark visibility if tampered with via DevTools
  useEffect(() => {
    const host = canvasHostRef.current;
    if (!host || !meta?.watermark_user) return;
    const ensureWatermark = () => {
      const el = watermarkRef.current;
      if (!el) return;
      el.style.display = 'grid';
      el.style.opacity = '0.22';
      el.style.visibility = 'visible';
      el.style.pointerEvents = 'none';
    };
    ensureWatermark();
    const observer = new MutationObserver(ensureWatermark);
    observer.observe(host, { attributes: true, childList: true, subtree: true });
    return () => observer.disconnect();
  }, [meta?.watermark_user, currentPage]);

  const watermarkStamp = `${meta?.watermark_user || 'Protected Copy'} • ${new Date().toLocaleDateString()}`;

  return (
    <div
      onContextMenu={(e) => e.preventDefault()}
      className={`flex flex-col bg-slate-950 border border-slate-800 overflow-hidden shadow-2xl select-none secure-viewer-container ${
        isFullscreen ? 'fixed inset-0 z-50 rounded-none' : 'relative w-full h-[calc(100dvh-5rem)] min-h-[640px] rounded-2xl'
      }`}
    >
      {/* Sticky File-Screen Header & Toolbar */}
      <div className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-2 p-2.5 sm:p-3 bg-slate-900 border-b border-slate-800 text-slate-200">
        <div className="flex items-center gap-2 min-w-0">
          <button
            type="button"
            onClick={() => setShowThumbnails((s) => !s)}
            className={`p-1.5 rounded-lg border text-xs ${
              showThumbnails
                ? 'bg-blue-600/20 border-blue-500/40 text-blue-300'
                : 'bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-100'
            }`}
            title="Toggle Thumbnails"
          >
            <PanelLeft className="w-4 h-4" />
          </button>
          <div className="w-8 h-8 rounded-lg bg-amber-500/10 border border-amber-500/20 text-amber-400 flex items-center justify-center shrink-0">
            <FileText className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h3 className="font-semibold text-xs sm:text-sm text-slate-100 truncate max-w-[160px] sm:max-w-xs">
                {meta?.title || 'Protected Material'}
              </h3>
              {isSolution && (
                <Badge variant="outline" className="bg-emerald-950/60 text-emerald-400 border-emerald-500/30 text-[10px] py-0">
                  Solutions
                </Badge>
              )}
            </div>
            <div className="flex items-center gap-1.5 text-[10px] text-slate-400 truncate">
              <ShieldCheck className="w-3 h-3 text-emerald-400 shrink-0" />
              <span className="truncate">{meta?.watermark_user || 'Anti-Leak Active • No Downloads'}</span>
            </div>
          </div>
        </div>

        {/* Toolbar Controls */}
        <div className="flex flex-wrap items-center gap-1.5">
          {/* Page Navigator with Jump Input */}
          <div className="flex items-center gap-1 bg-slate-950 px-2 py-1 rounded-lg border border-slate-800">
            <button
              type="button"
              onClick={handlePrevPage}
              disabled={currentPage <= 1}
              className="p-1 text-slate-400 hover:text-slate-100 disabled:opacity-30"
              title="Previous Page (Left Arrow)"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
            </button>
            <input
              type="number"
              min={1}
              max={totalPages}
              value={pageInput}
              onChange={(e) => setPageInput(e.target.value)}
              onBlur={() => {
                const n = parseInt(pageInput, 10);
                if (!Number.isNaN(n)) goToPage(n);
                else setPageInput(String(currentPage));
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  const n = parseInt(pageInput, 10);
                  if (!Number.isNaN(n)) goToPage(n);
                }
              }}
              aria-label="Page number"
              className="w-10 bg-slate-900 border border-slate-700 rounded px-1 py-0.5 text-center text-xs font-mono text-slate-100 focus:outline-none focus:border-blue-500"
            />
            <span className="text-xs font-mono text-slate-400 pr-1">/ {totalPages}</span>
            <button
              type="button"
              onClick={handleNextPage}
              disabled={currentPage >= totalPages}
              className="p-1 text-slate-400 hover:text-slate-100 disabled:opacity-30"
              title="Next Page (Right Arrow)"
            >
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Zoom & Fit Width */}
          <div className="hidden sm:flex items-center gap-1 bg-slate-950 px-2 py-1 rounded-lg border border-slate-800">
            <button
              type="button"
              onClick={() => handleZoom(-15)}
              className="p-1 text-slate-400 hover:text-slate-100"
              title="Zoom out (-)"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <span className="text-[11px] font-mono text-slate-300 w-10 text-center">{zoomLevel}%</span>
            <button
              type="button"
              onClick={() => handleZoom(15)}
              className="p-1 text-slate-400 hover:text-slate-100"
              title="Zoom in (+)"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={handleFitWidth}
              className="p-1 text-slate-400 hover:text-slate-100 border-l border-slate-800 pl-1.5"
              title="Fit Width / Reset"
            >
              <Maximize className="w-3 h-3" />
            </button>
          </div>

          {/* Rotate */}
          <button
            type="button"
            onClick={handleRotate}
            className="p-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-400 hover:text-slate-100"
            title="Rotate 90° (R)"
          >
            <RotateCw className="w-4 h-4" />
          </button>

          {/* Mark Completed */}
          <Button
            type="button"
            size="sm"
            variant={isCompleted ? 'secondary' : 'outline'}
            onClick={handleToggleCompleted}
            className={`h-8 px-2.5 text-xs gap-1 ${
              isCompleted ? 'bg-emerald-600/20 text-emerald-300 border-emerald-500/40' : 'border-slate-700 text-slate-300'
            }`}
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span className="hidden md:inline">{isCompleted ? 'Completed' : 'Mark Complete'}</span>
          </Button>

          {/* Fullscreen Toggle */}
          <button
            type="button"
            onClick={() => setIsFullscreen(!isFullscreen)}
            className="p-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-400 hover:text-slate-100"
            title={isFullscreen ? 'Exit Fullscreen (F)' : 'Fullscreen (F)'}
          >
            {isFullscreen ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
          </button>

          {onClose && (
            <Button
              variant="ghost"
              size="sm"
              onClick={onClose}
              className="text-xs text-slate-400 hover:text-slate-200 px-2"
            >
              Close
            </Button>
          )}
        </div>
      </div>

      {/* Main Reader Split: Optional Thumbnails Sidebar + Page Canvas */}
      <div className="flex-1 flex overflow-hidden">
        {showThumbnails && meta?.pages && (
          <div className="w-32 sm:w-40 shrink-0 border-r border-slate-800 bg-slate-900/60 overflow-y-auto p-2 space-y-2">
            {meta.pages.map((p) => (
              <button
                key={p.page_number}
                type="button"
                onClick={() => goToPage(p.page_number)}
                className={`w-full rounded-lg border p-1.5 text-left transition-all ${
                  p.page_number === currentPage
                    ? 'border-blue-500 bg-blue-500/10'
                    : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
                }`}
              >
                <div className="text-[10px] font-mono text-slate-400 mb-1">Page {p.page_number}</div>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={buildApiUrl(p.url)}
                  alt={`Thumbnail ${p.page_number}`}
                  loading="lazy"
                  className="w-full h-auto rounded border border-slate-800 pointer-events-none"
                />
              </button>
            ))}
          </div>
        )}

        {/* Viewer Body / Page Canvas */}
        <div
          ref={canvasHostRef}
          className="flex-1 overflow-auto p-4 sm:p-8 flex items-start justify-center bg-slate-950/95 relative"
        >
          {isLoading ? (
            <div className="my-auto flex flex-col items-center gap-2 text-slate-400">
              <Loader2 className="w-8 h-8 animate-spin text-amber-500" />
              <span className="text-xs">Preparing secure watermarked document...</span>
            </div>
          ) : errorMsg ? (
            <div className="my-auto text-center p-8 max-w-md space-y-3">
              <div className="w-12 h-12 rounded-2xl bg-rose-500/10 border border-rose-500/20 text-rose-400 flex items-center justify-center mx-auto">
                <Lock className="w-6 h-6" />
              </div>
              <h4 className="font-bold text-slate-200 text-base">Protected Content</h4>
              <p className="text-xs text-slate-400">{errorMsg}</p>
            </div>
          ) : currentPageItem ? (
            <div
              style={{ width: `${zoomLevel}%`, transform: `rotate(${rotation}deg)` }}
              className="transition-all duration-150 max-w-full flex justify-center shadow-2xl relative my-auto"
            >
              {/* Server-rendered watermarked page image */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={buildApiUrl(currentPageItem.url)}
                alt={`Page ${currentPage}`}
                onDragStart={(e) => e.preventDefault()}
                className="rounded-lg border border-slate-800 shadow-2xl w-full h-auto object-contain pointer-events-none select-none"
              />

              {/* Guarded diagonal repeating DOM watermark overlay */}
              <div
                ref={watermarkRef}
                aria-hidden="true"
                className="absolute inset-0 grid grid-cols-2 grid-rows-3 place-items-center pointer-events-none overflow-hidden opacity-20 select-none"
              >
                {[0, 1, 2, 3, 4, 5].map((idx) => (
                  <span
                    key={idx}
                    className="-rotate-30 text-[11px] sm:text-xs font-mono font-bold text-rose-400 whitespace-nowrap"
                  >
                    {watermarkStamp}
                  </span>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      </div>

      {/* Print protection stylesheet */}
      <style jsx global>{`
        @media print {
          .secure-viewer-container,
          body {
            display: none !important;
          }
        }
      `}</style>
    </div>
  );
};
