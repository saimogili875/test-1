'use client';

import { useState, useRef, useCallback } from 'react';
import { buildApiUrl } from '@/lib/api-client';
import { getUploadHeaders, isCsrfErrorResponse } from '@/lib/upload-headers';
import { validateUploadFile, formatUploadErrorMessage, FileValidationRules } from '@/lib/upload-utils';

export interface UseFileUploadOptions {
  rules?: FileValidationRules;
  onSuccess?: (response: unknown) => void;
  onError?: (errorMsg: string) => void;
}

export interface UploadRequestOptions {
  fieldName?: string;
  extraData?: Record<string, string | number | boolean>;
  rules?: FileValidationRules;
}

export function useFileUpload(defaultOptions: UseFileUploadOptions = {}) {
  const [isUploading, setIsUploading] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  const xhrRef = useRef<XMLHttpRequest | null>(null);
  const lastUploadRef = useRef<{
    file: File;
    endpoint: string;
    options?: UploadRequestOptions;
  } | null>(null);

  const cancelUpload = useCallback(() => {
    if (xhrRef.current) {
      xhrRef.current.abort();
      xhrRef.current = null;
    }
    setIsUploading(false);
    setProgress(null);
    setError('Upload cancelled.');
  }, []);

  const reset = useCallback(() => {
    if (xhrRef.current) {
      xhrRef.current.abort();
      xhrRef.current = null;
    }
    setIsUploading(false);
    setProgress(null);
    setError(null);
    setSuccess(false);
    lastUploadRef.current = null;
  }, []);

  const startUpload = useCallback(
    async <T = unknown>(
      file: File,
      endpoint: string,
      options: UploadRequestOptions = {}
    ): Promise<T | null> => {
      // 1. Client-side validation
      const activeRules = options.rules || defaultOptions.rules || {};
      const validation = validateUploadFile(file, activeRules);
      if (!validation.valid) {
        const errorMsg = validation.error || 'Invalid file.';
        setError(errorMsg);
        defaultOptions.onError?.(errorMsg);
        return null;
      }

      setError(null);
      setSuccess(false);
      setIsUploading(true);
      setProgress(0);

      lastUploadRef.current = { file, endpoint, options };

      const executeAttempt = async (
        forceRefreshCsrf: boolean,
        allowCsrfRetry: boolean
      ): Promise<T | null> => {
        return new Promise<T | null>((resolve) => {
          (async () => {
            try {
              const xhr = new XMLHttpRequest();
              xhrRef.current = xhr;

              const fullUrl = buildApiUrl(endpoint);
              xhr.open('POST', fullUrl);
              xhr.withCredentials = true;

              // Auth & CSRF headers (rebuilt on retry after forced CSRF refresh)
              const headers = await getUploadHeaders(forceRefreshCsrf);
              for (const [headerName, headerVal] of Object.entries(headers)) {
                xhr.setRequestHeader(headerName, headerVal);
              }

              xhr.upload.onprogress = (evt) => {
                if (evt.lengthComputable) {
                  const percent = Math.round((evt.loaded / evt.total) * 100);
                  setProgress(percent);
                }
              };

              xhr.onload = async () => {
                xhrRef.current = null;

                let responseData: unknown = null;
                try {
                  responseData = JSON.parse(xhr.responseText);
                } catch {
                  responseData = xhr.responseText;
                }

                // Auto-recover once if Django/DRF rejects due to a stale or missing CSRF token
                if (allowCsrfRetry && isCsrfErrorResponse(xhr.status, responseData)) {
                  setProgress(0);
                  const retryResult = await executeAttempt(true, false);
                  resolve(retryResult);
                  return;
                }

                setIsUploading(false);
                setProgress(null);

                if (xhr.status >= 200 && xhr.status < 300) {
                  setSuccess(true);
                  defaultOptions.onSuccess?.(responseData);
                  resolve(responseData as T);
                } else {
                  const errMessage = formatUploadErrorMessage(responseData || `HTTP ${xhr.status}`);
                  setError(errMessage);
                  defaultOptions.onError?.(errMessage);
                  resolve(null);
                }
              };

              xhr.onerror = () => {
                xhrRef.current = null;
                setIsUploading(false);
                setProgress(null);
                const errMessage = formatUploadErrorMessage('Network connection error.');
                setError(errMessage);
                defaultOptions.onError?.(errMessage);
                resolve(null);
              };

              xhr.onabort = () => {
                xhrRef.current = null;
                setIsUploading(false);
                setProgress(null);
                const errMessage = formatUploadErrorMessage('Upload was cancelled.');
                setError(errMessage);
                defaultOptions.onError?.(errMessage);
                resolve(null);
              };

              // Prepare multipart payload
              const formData = new FormData();
              formData.append(options.fieldName || 'image', file);

              if (options.extraData) {
                for (const [key, val] of Object.entries(options.extraData)) {
                  formData.append(key, String(val));
                }
              }

              xhr.send(formData);
            } catch (err: unknown) {
              xhrRef.current = null;
              setIsUploading(false);
              setProgress(null);
              const errMessage = formatUploadErrorMessage(err);
              setError(errMessage);
              defaultOptions.onError?.(errMessage);
              resolve(null);
            }
          })();
        });
      };

      return executeAttempt(false, true);
    },
    [defaultOptions]
  );

  const retry = useCallback(async () => {
    if (!lastUploadRef.current) return null;
    const { file, endpoint, options } = lastUploadRef.current;
    // Force a fresh CSRF token before retrying manually
    await getUploadHeaders(true);
    return startUpload(file, endpoint, options);
  }, [startUpload]);

  return {
    isUploading,
    progress,
    error,
    success,
    startUpload,
    cancelUpload,
    retry,
    reset,
  };
}
