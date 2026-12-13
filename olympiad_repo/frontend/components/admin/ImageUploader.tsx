'use client';

import React, { useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import {
  Upload,
  Image as ImageIcon,
  X,
  Loader2,
  AlertCircle,
  CheckCircle2,
  RotateCcw,
} from 'lucide-react';
import { useFileUpload } from '@/hooks/use-file-upload';

export interface ImageUploaderProps {
  value: string;
  onChange: (url: string) => void;
  onUploadingChange?: (uploading: boolean) => void;
  disabled?: boolean;
  label?: string;
  sublabel?: string;
  aspectRatioLabel?: string;
  placeholder?: string;
  previewAlt?: string;
  previewFallback?: string;
  uploadEndpoint?: string;
  fieldName?: string;
}

export function ImageUploader({
  value,
  onChange,
  onUploadingChange,
  disabled = false,
  label = 'Upload Image',
  sublabel = 'Max 5MB (JPG, PNG, WebP)',
  aspectRatioLabel = 'Auto-compressed to WebP',
  placeholder = 'https://... or /images/...',
  previewAlt = 'Preview',
  previewFallback = '/images/hero/slide-1.jpg',
  uploadEndpoint = '/admin-panel/courses/upload-image/',
  fieldName = 'image',
}: ImageUploaderProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [dragActive, setDragActive] = useState(false);

  const {
    isUploading,
    progress,
    error,
    success,
    startUpload,
    cancelUpload,
    retry,
    reset,
  } = useFileUpload({
    rules: {
      kind: 'IMAGE',
      maxSizeBytes: 5 * 1024 * 1024,
      allowedMimeTypes: ['image/jpeg', 'image/png', 'image/webp'],
      allowedExtensions: ['jpg', 'jpeg', 'png', 'webp'],
    },
    onSuccess: (res) => {
      onUploadingChange?.(false);
      const data = res as { image_url?: string };
      if (data?.image_url) {
        onChange(data.image_url);
      }
    },
    onError: () => {
      onUploadingChange?.(false);
    },
  });

  const handleFile = async (file: File) => {
    onUploadingChange?.(true);
    await startUpload(file, uploadEndpoint, { fieldName });
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (disabled || isUploading) return;

    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFile(e.dataTransfer.files[0]);
    }
  };

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (!disabled && !isUploading) {
      setDragActive(true);
    }
  };

  const handleDragLeave = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
  };

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      handleFile(e.target.files[0]);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <label className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
          <ImageIcon className="w-3.5 h-3.5 text-indigo-400" />
          {label}
        </label>
        <span className="text-[11px] text-slate-500">{sublabel}</span>
      </div>

      {/* Upload Dropzone */}
      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onClick={() => !disabled && !isUploading && fileInputRef.current?.click()}
        className={`relative border-2 border-dashed rounded-xl p-4 text-center cursor-pointer transition-colors ${
          dragActive
            ? 'border-indigo-500 bg-indigo-500/10'
            : 'border-slate-800 hover:border-slate-700 bg-slate-950/60'
        } ${disabled || isUploading ? 'opacity-70 cursor-not-allowed' : ''}`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          className="hidden"
          disabled={disabled || isUploading}
          onChange={handleChange}
        />

        <div className="flex flex-col items-center justify-center gap-2 py-2">
          {isUploading ? (
            <div className="flex flex-col items-center gap-2 py-1 w-full max-w-xs mx-auto">
              <Loader2 className="w-6 h-6 text-indigo-400 animate-spin" />
              <span className="text-xs font-medium text-slate-200">
                {progress !== null && progress > 0
                  ? `Uploading to Cloudflare R2... ${progress}%`
                  : 'Compressing & uploading to Cloudflare R2...'}
              </span>
              {progress !== null && progress > 0 && (
                <div className="w-full bg-slate-800 rounded-full h-1.5 overflow-hidden">
                  <div
                    className="bg-indigo-500 h-full transition-all duration-200"
                    style={{ width: `${progress}%` }}
                  />
                </div>
              )}
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={(e) => {
                  e.stopPropagation();
                  cancelUpload();
                  onUploadingChange?.(false);
                }}
                className="mt-1 h-6 px-2.5 text-xs text-rose-400 hover:text-rose-300 hover:bg-rose-950/40"
              >
                Cancel Upload
              </Button>
            </div>
          ) : (
            <>
              <div className="w-10 h-10 rounded-full bg-slate-900 border border-slate-800 flex items-center justify-center text-slate-400 group-hover:text-indigo-400">
                <Upload className="w-4 h-4 text-slate-300" />
              </div>
              <div className="space-y-0.5">
                <p className="text-xs font-medium text-slate-200">
                  <span className="text-indigo-400 underline">Click to upload</span> or drag and drop
                </p>
                <p className="text-[11px] text-slate-500">{aspectRatioLabel}</p>
              </div>
            </>
          )}
        </div>
      </div>

      {/* Status Messages */}
      {error && (
        <div className="flex items-start justify-between gap-2 p-2.5 rounded-lg bg-rose-950/40 border border-rose-800/60 text-rose-300 text-xs">
          <div className="flex items-start gap-2 min-w-0">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span className="break-words">{error}</span>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => retry()}
              className="h-6 px-2 text-xs text-rose-300 hover:text-rose-100 hover:bg-rose-900/50"
            >
              <RotateCcw className="w-3 h-3 mr-1" />
              Retry
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => reset()}
              className="h-6 w-6 p-0 text-rose-400 hover:text-rose-200"
            >
              <X className="w-3.5 h-3.5" />
            </Button>
          </div>
        </div>
      )}

      {success && (
        <div className="flex items-center gap-2 p-2.5 rounded-lg bg-emerald-950/40 border border-emerald-800/60 text-emerald-300 text-xs">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>Image uploaded and processed successfully!</span>
        </div>
      )}

      {/* Preview Card */}
      {value && (
        <div className="flex items-center gap-3 p-2.5 rounded-lg bg-slate-900/60 border border-slate-800">
          <div className="relative w-16 h-12 rounded bg-slate-950 border border-slate-800 overflow-hidden shrink-0">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={value}
              alt={previewAlt}
              className="w-full h-full object-cover"
              onError={(e) => {
                (e.target as HTMLImageElement).src = previewFallback;
              }}
            />
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-[11px] font-medium text-slate-300 truncate">{value}</p>
            <p className="text-[10px] text-slate-500">Active Image URL</p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={(e) => {
              e.stopPropagation();
              onChange('');
            }}
            disabled={disabled || isUploading}
            className="h-7 px-2 text-slate-400 hover:text-rose-400 hover:bg-rose-950/30"
          >
            <X className="w-3.5 h-3.5 mr-1" />
            Clear
          </Button>
        </div>
      )}

      {/* Manual URL input fallback */}
      <div>
        <label className="block text-[11px] text-slate-400 mb-1">Or enter image URL manually:</label>
        <input
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled || isUploading}
          placeholder={placeholder}
          className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-indigo-500"
        />
      </div>
    </div>
  );
}
