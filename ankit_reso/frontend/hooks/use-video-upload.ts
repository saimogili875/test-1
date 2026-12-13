'use client';

import { useState, useRef, useCallback } from 'react';
import { apiClient } from '@/lib/api-client';

export interface VideoUploadState {
  isUploading: boolean;
  progressPercent: number;
  uploadedBytes: number;
  totalBytes: number;
  currentPart: number;
  totalParts: number;
  statusText: string;
  error: string | null;
  videoId: string | null;
  uniqueKey: string | null;
  uploadId: string | null;
}

export interface VideoUploadSuccessResult {
  videoId: string;
  key: string;
  title: string;
  warning?: string;
}

export interface UseVideoUploadOptions {
  onSuccess?: (result: VideoUploadSuccessResult) => void;
  onError?: (error: Error) => void;
}

export function useVideoUpload(options: UseVideoUploadOptions = {}) {
  const [uploadState, setUploadState] = useState<VideoUploadState>({
    isUploading: false,
    progressPercent: 0,
    uploadedBytes: 0,
    totalBytes: 0,
    currentPart: 0,
    totalParts: 0,
    statusText: '',
    error: null,
    videoId: null,
    uniqueKey: null,
    uploadId: null,
  });

  const abortControllerRef = useRef<AbortController | null>(null);

  const startUpload = useCallback(
    async (file: File, title: string, lectureId?: string | number | null) => {
      if (!file) return null;

      // Clean, validate filename
      const cleanTitle = title.trim() || file.name.replace(/\.[^/.]+$/, '');
      const abortController = new AbortController();
      abortControllerRef.current = abortController;

      setUploadState({
        isUploading: true,
        progressPercent: 0,
        uploadedBytes: 0,
        totalBytes: file.size,
        currentPart: 0,
        totalParts: 0,
        statusText: 'Initiating multipart upload with Cloudflare R2...',
        error: null,
        videoId: null,
        uniqueKey: null,
        uploadId: null,
      });

      let uploadId = '';
      let uniqueKey = '';
      let videoId = '';

      try {
        // Step 1: Initiate Multipart Upload on Django backend
        const initRes = await apiClient.post<{
          upload_id: string;
          key: string;
          video_id: string;
          part_size: number;
          estimated_parts: number;
        }>('/content/videos/upload/initiate/', {
          filename: file.name,
          file_size: file.size,
          content_type: file.type || 'video/mp4',
          title: cleanTitle,
          lecture_id: lectureId || null,
        });

        uploadId = initRes.upload_id;
        uniqueKey = initRes.key;
        videoId = initRes.video_id;
        const partSize = initRes.part_size || 10 * 1024 * 1024;
        const totalParts = initRes.estimated_parts || Math.ceil(file.size / partSize);

        setUploadState((prev) => ({
          ...prev,
          uploadId,
          uniqueKey,
          videoId,
          totalParts,
          statusText: `Uploading 0 of ${totalParts} chunks...`,
        }));

        // Step 2: Upload each part sequentially with presigned PUT URLs
        const completedParts: Array<{ PartNumber: number; ETag: string }> = [];

        for (let partNumber = 1; partNumber <= totalParts; partNumber++) {
          if (abortController.signal.aborted) {
            throw new Error('Upload cancelled by user.');
          }

          const start = (partNumber - 1) * partSize;
          const end = Math.min(file.size, partNumber * partSize);
          const chunk = file.slice(start, end);

          // Fetch presigned part upload URL
          const partUrlRes = await apiClient.post<{
            upload_url: string;
            part_number: number;
          }>('/content/videos/upload/part-url/', {
            key: uniqueKey,
            upload_id: uploadId,
            part_number: partNumber,
          });

          // Direct PUT to R2 with retry
          let partEtag = '';
          let lastError: Error | null = null;
          for (let attempt = 1; attempt <= 3; attempt++) {
            try {
              const putRes = await fetch(partUrlRes.upload_url, {
                method: 'PUT',
                body: chunk,
                signal: abortController.signal,
              });

              if (!putRes.ok) {
                throw new Error(`R2 HTTP ${putRes.status}: ${putRes.statusText}`);
              }

              const rawEtag = putRes.headers.get('ETag') || putRes.headers.get('etag') || '';
              partEtag = rawEtag.replace(/"/g, '').trim();
              if (!partEtag) {
                const corsErr = new Error(
                  'Upload blocked by storage settings (CORS). The ETag header is not exposed.'
                );
                corsErr.name = 'CorsExposeHeaderError';
                throw corsErr;
              }
              break;
            } catch (err: unknown) {
              lastError = err instanceof Error ? err : new Error('Chunk PUT failed');
              if (lastError.name === 'CorsExposeHeaderError' || attempt === 3) throw lastError;
              await new Promise((resolve) => setTimeout(resolve, 1000 * attempt));
            }
          }

          completedParts.push({ PartNumber: partNumber, ETag: partEtag });

          const pct = Math.round((partNumber / totalParts) * 100);
          setUploadState((prev) => ({
            ...prev,
            currentPart: partNumber,
            uploadedBytes: end,
            progressPercent: pct,
            statusText: `Uploaded chunk ${partNumber} / ${totalParts} (${pct}%)`,
          }));
        }

        // Step 3: Complete Multipart Upload
        setUploadState((prev) => ({
          ...prev,
          statusText: 'Assembling chunks and queueing HLS transcode in Celery...',
        }));

        const completeRes = await apiClient.post<{ warning?: string }>('/content/videos/upload/complete/', {
          video_id: videoId,
          key: uniqueKey,
          upload_id: uploadId,
          parts: completedParts,
          lecture_id: lectureId || undefined,
        });

        const successResult: VideoUploadSuccessResult = {
          videoId,
          key: uniqueKey,
          title: cleanTitle,
          warning: completeRes?.warning,
        };

        setUploadState({
          isUploading: false,
          progressPercent: 100,
          uploadedBytes: file.size,
          totalBytes: file.size,
          currentPart: totalParts,
          totalParts,
          statusText: 'Completed & Queued for Transcoding!',
          error: null,
          videoId,
          uniqueKey,
          uploadId,
        });

        if (options.onSuccess) {
          options.onSuccess(successResult);
        }

        return successResult;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : 'Multipart upload failed';
        setUploadState((prev) => ({
          ...prev,
          isUploading: false,
          error: msg,
          statusText: 'Upload failed.',
        }));

        if (uniqueKey && uploadId) {
          apiClient.post('/content/videos/upload/abort/', {
            key: uniqueKey,
            upload_id: uploadId,
            video_id: videoId || undefined,
          }).catch(() => {});
        }

        const errorObj = err instanceof Error ? err : new Error(msg);
        if (options.onError) {
          options.onError(errorObj);
        }
        return null;
      }
    },
    [options]
  );

  const cancelUpload = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    setUploadState((prev) => ({
      ...prev,
      isUploading: false,
      statusText: 'Upload cancelled.',
    }));
  }, []);

  const resetUpload = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    setUploadState({
      isUploading: false,
      progressPercent: 0,
      uploadedBytes: 0,
      totalBytes: 0,
      currentPart: 0,
      totalParts: 0,
      statusText: '',
      error: null,
      videoId: null,
      uniqueKey: null,
      uploadId: null,
    });
  }, []);

  return {
    uploadState,
    startUpload,
    cancelUpload,
    resetUpload,
  };
}
