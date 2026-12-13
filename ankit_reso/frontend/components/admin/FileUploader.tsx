'use client';

import React, { useState, useRef } from 'react';
import { apiClient } from '@/lib/api-client';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import {
  Upload,
  FileText,
  AlertCircle,
  Loader2,
  X,
  RotateCcw,
} from 'lucide-react';
import { validateUploadFile, formatUploadErrorMessage } from '@/lib/upload-utils';

export interface AssetDetails {
  id: string;
  kind: 'PDF' | 'IMAGE';
  r2_key: string;
  original_filename: string;
  size_bytes: number;
  content_type: string;
  sha256: string;
  used_in?: Array<{ course_id: string; course_title: string; section_title: string; item_title: string }>;
  used_in_courses_count?: number;
  used_in_courses_label?: string;
  created_at?: string;
}

export interface FileUploaderProps {
  kind: 'PDF' | 'IMAGE';
  label: string;
  accept?: string;
  currentAsset?: AssetDetails | null;
  legacyKey?: string;
  onSuccess: (asset: AssetDetails) => void;
  onClear?: () => void;
  disabled?: boolean;
  className?: string;
}

export function FileUploader({
  kind,
  label,
  accept = kind === 'PDF' ? 'application/pdf' : 'image/jpeg,image/png,image/webp',
  currentAsset,
  legacyKey,
  onSuccess,
  onClear,
  disabled = false,
  className = '',
}: FileUploaderProps) {
  const [isDragging, setIsDragging] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const xhrRef = useRef<XMLHttpRequest | null>(null);
  const abortKeyRef = useRef<string | null>(null);
  const lastFileRef = useRef<File | null>(null);

  // Compute SHA-256 in browser using Web Crypto API
  const computeSHA256 = async (file: File): Promise<string> => {
    const buffer = await file.arrayBuffer();
    const digestBuffer = await crypto.subtle.digest('SHA-256', buffer);
    const hashArray = Array.from(new Uint8Array(digestBuffer));
    return hashArray.map((b) => b.toString(16).padStart(2, '0')).join('');
  };

  const formatFileSize = (bytes: number): string => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  const handleFile = async (file: File) => {
    if (!file) return;

    lastFileRef.current = file;

    // Standardized file validation
    const validation = validateUploadFile(file, {
      kind,
      maxSizeBytes: kind === 'PDF' ? 100 * 1024 * 1024 : 5 * 1024 * 1024,
    });
    if (!validation.valid) {
      setErrorMessage(validation.error || 'Invalid file format or size.');
      return;
    }

    setErrorMessage(null);
    setIsProcessing(true);
    setStatusMessage('Computing cryptographic checksum (SHA-256)...');
    setUploadProgress(null);

    try {
      const sha256 = await computeSHA256(file);

      setStatusMessage('Checking server deduplication library...');
      // 1. Init upload
      const initRes = await apiClient.post<{
        reused: boolean;
        asset_id?: string;
        asset?: AssetDetails;
        upload_url?: string;
        key?: string;
        kind?: string;
      }>('/api/admin-panel/assets/init/', {
        filename: file.name,
        content_type: file.type,
        size_bytes: file.size,
        kind,
        sha256,
      });

      if (initRes.reused && initRes.asset) {
        setStatusMessage('Deduplicated: Reusing existing asset in library!');
        setIsProcessing(false);
        onSuccess(initRes.asset);
        return;
      }

      const uploadUrl = initRes.upload_url;
      const key = initRes.key;
      if (!uploadUrl || !key) {
        throw new Error('Upload initialization failed: missing upload URL or key.');
      }
      abortKeyRef.current = key;

      // 2. Upload directly to Cloudflare R2 via presigned PUT
      setStatusMessage('Uploading directly to secure Cloudflare R2 storage...');
      setUploadProgress(0);

      await new Promise<void>((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhrRef.current = xhr;

        xhr.upload.onprogress = (event) => {
          if (event.lengthComputable) {
            const percent = Math.round((event.loaded / event.total) * 100);
            setUploadProgress(percent);
          }
        };

        xhr.onload = () => {
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve();
          } else {
            reject(new Error(`Storage upload failed with HTTP status ${xhr.status}`));
          }
        };

        xhr.onerror = () => reject(new Error('Network error during file upload to storage.'));
        xhr.onabort = () => reject(new Error('Upload was aborted.'));

        xhr.open('PUT', uploadUrl);
        xhr.setRequestHeader('Content-Type', file.type);
        xhr.send(file);
      });

      // 3. Register completed asset
      setStatusMessage('Finalizing asset record...');
      const completeRes = await apiClient.post<AssetDetails>('/api/admin-panel/assets/complete/', {
        key,
        original_filename: file.name,
        size_bytes: file.size,
        content_type: file.type,
        sha256,
        kind,
      });

      abortKeyRef.current = null;
      setIsProcessing(false);
      setUploadProgress(null);
      setStatusMessage(null);
      onSuccess(completeRes);
    } catch (err: unknown) {
      setIsProcessing(false);
      setUploadProgress(null);
      setStatusMessage(null);
      const msg = formatUploadErrorMessage(err);
      setErrorMessage(msg);

      // Abort orphaned R2 key if needed
      if (abortKeyRef.current) {
        apiClient.post('/api/admin-panel/assets/abort/', { key: abortKeyRef.current }).catch(() => {});
        abortKeyRef.current = null;
      }
    }
  };

  const handleCancelUpload = () => {
    if (xhrRef.current) {
      xhrRef.current.abort();
      xhrRef.current = null;
    }
    if (abortKeyRef.current) {
      apiClient.post('/api/admin-panel/assets/abort/', { key: abortKeyRef.current }).catch(() => {});
      abortKeyRef.current = null;
    }
    setIsProcessing(false);
    setUploadProgress(null);
    setStatusMessage(null);
    setErrorMessage('Upload cancelled.');
  };

  return (
    <div className={`space-y-2 ${className}`}>
      <label className="block text-xs font-medium text-slate-300">
        {label}
      </label>

      {/* Already attached asset preview */}
      {currentAsset ? (
        <div className="flex items-center justify-between p-3 bg-slate-900 border border-emerald-500/30 rounded-lg">
          <div className="flex items-center gap-2.5 min-w-0">
            <FileText className="w-5 h-5 text-emerald-400 shrink-0" />
            <div className="min-w-0">
              <p className="text-xs font-semibold text-slate-200 truncate">
                {currentAsset.original_filename}
              </p>
              <div className="flex items-center gap-2 mt-0.5 text-[11px] text-slate-400">
                <span>{formatFileSize(currentAsset.size_bytes)}</span>
                <span>•</span>
                <span className="font-mono text-[10px] text-slate-500 truncate">
                  {currentAsset.sha256 ? currentAsset.sha256.slice(0, 10) : ''}
                </span>
                <Badge variant="outline" className="text-[10px] py-0 px-1.5 border-emerald-500/40 text-emerald-400 bg-emerald-950/30">
                  Attached
                </Badge>
                {(currentAsset.used_in_courses_label || (currentAsset.used_in && currentAsset.used_in.length > 0)) && (
                  <Badge variant="outline" className="text-[10px] py-0 px-1.5 border-purple-500/40 text-purple-400 bg-purple-950/30">
                    {currentAsset.used_in_courses_label || `Used in ${currentAsset.used_in?.length} course${currentAsset.used_in?.length !== 1 ? 's' : ''}`}
                  </Badge>
                )}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-1.5 shrink-0 ml-2">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={disabled}
              onClick={() => fileInputRef.current?.click()}
              className="text-xs text-slate-400 hover:text-slate-200 h-7 px-2"
            >
              <RotateCcw className="w-3.5 h-3.5 mr-1" />
              Replace
            </Button>
            {onClear && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={disabled}
                onClick={onClear}
                className="text-xs text-rose-400 hover:text-rose-300 hover:bg-rose-950/20 h-7 w-7 p-0"
              >
                <X className="w-3.5 h-3.5" />
              </Button>
            )}
          </div>
        </div>
      ) : legacyKey ? (
        <div className="flex items-center justify-between p-3 bg-slate-900 border border-amber-500/30 rounded-lg">
          <div className="flex items-center gap-2.5 min-w-0">
            <FileText className="w-5 h-5 text-amber-400 shrink-0" />
            <div className="min-w-0">
              <p className="text-xs font-medium text-slate-200 truncate font-mono">
                {legacyKey}
              </p>
              <Badge variant="outline" className="text-[10px] py-0 px-1.5 mt-1 border-amber-500/40 text-amber-400 bg-amber-950/30">
                Legacy Key
              </Badge>
            </div>
          </div>
          <div className="flex items-center gap-1.5 shrink-0 ml-2">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={disabled}
              onClick={() => fileInputRef.current?.click()}
              className="text-xs text-amber-300 hover:text-amber-200 h-7 px-2"
            >
              <Upload className="w-3.5 h-3.5 mr-1" />
              Upload Asset
            </Button>
            {onClear && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={disabled}
                onClick={onClear}
                className="text-xs text-rose-400 hover:text-rose-300 hover:bg-rose-950/20 h-7 w-7 p-0"
              >
                <X className="w-3.5 h-3.5" />
              </Button>
            )}
          </div>
        </div>
      ) : (
        /* Dropzone / Upload area */
        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!disabled && !isProcessing) setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            if (disabled || isProcessing) return;
            const dropped = e.dataTransfer.files[0];
            if (dropped) handleFile(dropped);
          }}
          className={`border-2 border-dashed rounded-lg p-4 text-center transition-all ${
            isDragging
              ? 'border-amber-500 bg-amber-950/20'
              : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
          } ${disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}
          onClick={() => {
            if (!disabled && !isProcessing) fileInputRef.current?.click();
          }}
        >
          {isProcessing ? (
            <div className="space-y-2 py-1">
              <div className="flex items-center justify-center gap-2 text-amber-400 text-xs font-medium">
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>{statusMessage || 'Processing file...'}</span>
              </div>
              {uploadProgress !== null && (
                <div className="w-full max-w-xs mx-auto space-y-1">
                  <div className="w-full bg-slate-800 rounded-full h-1.5 overflow-hidden">
                    <div
                      className="bg-amber-500 h-1.5 rounded-full transition-all duration-300"
                      style={{ width: `${uploadProgress}%` }}
                    />
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span>{uploadProgress}%</span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        handleCancelUpload();
                      }}
                      className="text-rose-400 hover:text-rose-300"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="flex flex-col items-center justify-center py-2">
              <Upload className="w-6 h-6 text-slate-500 mb-1.5" />
              <p className="text-xs font-medium text-slate-300">
                Click or drag & drop to upload {kind === 'PDF' ? 'PDF' : 'Image'}
              </p>
              <p className="text-[11px] text-slate-500 mt-0.5">
                {kind === 'PDF' ? 'PDF files up to 100 MB' : 'PNG, JPG, WebP up to 10 MB'} • Instant deduplication
              </p>
            </div>
          )}
        </div>
      )}

      {errorMessage && (
        <div className="flex items-center justify-between gap-2 p-2 rounded-lg bg-rose-950/30 border border-rose-800/40 text-xs text-rose-300">
          <div className="flex items-center gap-1.5 min-w-0">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            <span className="break-words">{errorMessage}</span>
          </div>
          {lastFileRef.current && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                if (lastFileRef.current) handleFile(lastFileRef.current);
              }}
              className="h-6 px-2 text-xs text-rose-300 hover:text-rose-100 hover:bg-rose-900/50 shrink-0"
            >
              <RotateCcw className="w-3 h-3 mr-1" />
              Retry
            </Button>
          )}
        </div>
      )}

      <input
        ref={fileInputRef}
        type="file"
        accept={accept}
        className="hidden"
        onChange={(e) => {
          const selected = e.target.files?.[0];
          if (selected) handleFile(selected);
          // reset so same file can be re-selected if needed
          e.target.value = '';
        }}
      />
    </div>
  );
}
