'use client';

import { useEffect, useState } from 'react';

/**
 * Manages a Blob/File object URL and guarantees URL.revokeObjectURL is called
 * when the file changes, is cleared (e.g. on upload success/cancel), or on unmount.
 */
export function useObjectUrl(file: Blob | File | null | undefined): string | null {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!file) {
      setObjectUrl(null);
      return;
    }
    const url = URL.createObjectURL(file);
    setObjectUrl(url);
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [file]);

  return objectUrl;
}

/**
 * Triggers a client-side file download from a Blob and immediately revokes its object URL.
 */
export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  try {
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
  } finally {
    if (a.parentNode) {
      a.parentNode.removeChild(a);
    }
    URL.revokeObjectURL(url);
  }
}
