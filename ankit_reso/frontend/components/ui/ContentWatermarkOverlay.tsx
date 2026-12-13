'use client';

import React from 'react';
import { useAuth } from '@/hooks/use-auth';

interface ContentWatermarkOverlayProps {
  text?: string | null;
  className?: string;
}

/**
 * Non-interactive tiled watermark overlay showing the authenticated student's
 * name and immutable Student ID across protected interactive DPP and Exam screens.
 */
export function ContentWatermarkOverlay({ text, className = '' }: ContentWatermarkOverlayProps) {
  const { user } = useAuth();

  const fallbackText = user
    ? [
        user.full_name || [user.first_name, user.last_name].filter(Boolean).join(' ') || user.email,
        user.student_profile?.student_code,
      ]
        .filter(Boolean)
        .join(' • ')
    : '';

  const label = (text || fallbackText).trim();
  if (!label) return null;

  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none select-none overflow-hidden ${className}`}
    >
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-12 w-full h-full items-center justify-items-center opacity-[0.065]">
        {Array.from({ length: 9 }).map((_, idx) => (
          <span
            key={idx}
            className="text-xs sm:text-sm font-mono font-bold tracking-widest text-slate-200 whitespace-nowrap -rotate-24"
          >
            {label}
          </span>
        ))}
      </div>
    </div>
  );
}
