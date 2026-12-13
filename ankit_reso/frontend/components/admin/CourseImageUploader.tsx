'use client';

import React from 'react';
import { ImageUploader } from './ImageUploader';

export interface CourseImageUploaderProps {
  value: string;
  onChange: (url: string) => void;
  onUploadingChange?: (uploading: boolean) => void;
  disabled?: boolean;
}

export function CourseImageUploader({
  value,
  onChange,
  onUploadingChange,
  disabled = false,
}: CourseImageUploaderProps) {
  return (
    <ImageUploader
      value={value}
      onChange={onChange}
      onUploadingChange={onUploadingChange}
      disabled={disabled}
      label="Course Cover Image"
      sublabel="Max 5MB (JPG, PNG, WebP)"
      aspectRatioLabel="Auto-compressed to WebP (max 1200px width)"
      uploadEndpoint="/admin-panel/courses/upload-image/"
      placeholder="/images/hero/slide-1.jpg or https://..."
      previewAlt="Course Cover"
      previewFallback="/images/hero/slide-1.jpg"
    />
  );
}
