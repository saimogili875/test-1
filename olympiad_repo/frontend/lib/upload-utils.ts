import { ApiError } from '@/lib/api-client';

export type FileUploadKind = 'PDF' | 'IMAGE' | 'VIDEO' | 'ANY';

export interface FileValidationRules {
  kind?: FileUploadKind;
  maxSizeBytes?: number;
  allowedExtensions?: string[];
  allowedMimeTypes?: string[];
}

export interface ValidationResult {
  valid: boolean;
  error?: string;
}

export const DEFAULT_MAX_SIZE_MAP: Record<FileUploadKind, number> = {
  PDF: 100 * 1024 * 1024, // 100 MB
  IMAGE: 5 * 1024 * 1024,  // 5 MB
  VIDEO: 2 * 1024 * 1024 * 1024, // 2 GB
  ANY: 100 * 1024 * 1024,
};

export const DEFAULT_MIME_TYPES: Record<FileUploadKind, string[]> = {
  PDF: ['application/pdf'],
  IMAGE: ['image/jpeg', 'image/png', 'image/webp'],
  VIDEO: ['video/mp4', 'video/quicktime', 'video/webm'],
  ANY: [],
};

export const DEFAULT_EXTENSIONS: Record<FileUploadKind, string[]> = {
  PDF: ['pdf'],
  IMAGE: ['jpg', 'jpeg', 'png', 'webp'],
  VIDEO: ['mp4', 'mov', 'webm'],
  ANY: [],
};

/**
 * Validates a file on the client side prior to upload.
 */
export function validateUploadFile(file: File, rules: FileValidationRules = {}): ValidationResult {
  if (!file) {
    return { valid: false, error: 'No file selected.' };
  }

  const kind = rules.kind || 'ANY';
  const maxSize = rules.maxSizeBytes ?? DEFAULT_MAX_SIZE_MAP[kind];
  const allowedMimes = rules.allowedMimeTypes ?? DEFAULT_MIME_TYPES[kind];
  const allowedExts = rules.allowedExtensions ?? DEFAULT_EXTENSIONS[kind];

  // Extension check
  const filename = file.name || '';
  const ext = filename.split('.').pop()?.toLowerCase() || '';

  if (allowedExts.length > 0 && !allowedExts.includes(ext)) {
    return {
      valid: false,
      error: `Invalid file extension .${ext}. Allowed extensions: ${allowedExts.map((e) => `.${e}`).join(', ')}.`,
    };
  }

  // MIME type check (soft check: some systems report empty or generic mime types, so check extension too)
  if (allowedMimes.length > 0 && file.type) {
    const isMimeMatch = allowedMimes.includes(file.type.toLowerCase());
    if (!isMimeMatch && allowedExts.length > 0 && !allowedExts.includes(ext)) {
      return {
        valid: false,
        error: `Invalid file type (${file.type}). Allowed types: ${allowedMimes.join(', ')}.`,
      };
    }
  }

  // Size check
  if (file.size > maxSize) {
    const maxMb = (maxSize / (1024 * 1024)).toFixed(0);
    const fileMb = (file.size / (1024 * 1024)).toFixed(1);
    return {
      valid: false,
      error: `File size (${fileMb} MB) exceeds maximum allowed limit of ${maxMb} MB.`,
    };
  }

  return { valid: true };
}

/**
 * Translates backend API or network errors into user-readable messages,
 * specifically handling R2 storage misconfiguration, magic-byte checks,
 * rate limits, and network aborts.
 */
export function formatUploadErrorMessage(error: unknown): string {
  if (!error) return 'Upload failed. Please try again.';

  let rawMessage = '';
  let statusCode = 0;

  if (error instanceof ApiError) {
    rawMessage = error.message || '';
    statusCode = error.status || 0;
  } else if (error instanceof Error) {
    rawMessage = error.message || '';
  } else if (typeof error === 'string') {
    rawMessage = error;
  } else if (typeof error === 'object' && error !== null) {
    const errObj = error as Record<string, unknown>;
    rawMessage = String(errObj.error || errObj.detail || errObj.message || JSON.stringify(error));
  }

  const lower = rawMessage.toLowerCase();

  // 1. Storage not configured (R2 / Cloudflare)
  if (
    lower.includes('storage (r2) is not configured') ||
    lower.includes('storage_not_configured') ||
    lower.includes('r2_* environment variables') ||
    lower.includes('r2 storage is not configured') ||
    statusCode === 503
  ) {
    return 'Cloudflare R2 storage is not configured on the server. Please check the backend R2_* environment variables or contact the system administrator.';
  }

  // 2. Magic byte / corrupted file validation failure
  if (
    lower.includes('magic bytes') ||
    lower.includes('invalid file format') ||
    lower.includes('not a valid image') ||
    lower.includes('cannot be identified') ||
    lower.includes('corrupted')
  ) {
    return 'The uploaded file appears corrupted or has an invalid file signature (magic bytes). Please re-save or re-export the original file and try again.';
  }

  // 3. File size exceeded
  if (
    statusCode === 413 ||
    lower.includes('maximum allowed size') ||
    lower.includes('too large') ||
    lower.includes('file exceeds')
  ) {
    return 'The file size exceeds the server upload limit.';
  }

  // 4. Rate throttling / rate limit
  if (statusCode === 429 || lower.includes('throttle') || lower.includes('too many requests')) {
    return 'Too many upload attempts in a short period. Please wait a minute before retrying.';
  }

  // 5. Authentication / Authorization
  if (statusCode === 401) {
    return 'Your session has expired. Please sign in again before uploading.';
  }
  if (statusCode === 403) {
    return 'You do not have administrative permission to upload files to this section.';
  }

  // 6. Abort / Cancel
  if (lower.includes('abort') || lower.includes('cancel')) {
    return 'Upload was cancelled.';
  }

  // 7. Network connectivity
  if (lower.includes('network') || lower.includes('connection') || lower.includes('failed to fetch')) {
    return 'Network connection issue while uploading. Please verify your internet connection and try again.';
  }

  return rawMessage || 'Upload failed. Please try again.';
}
