'use client';

import React, { useEffect, useState } from 'react';
import { Trophy } from 'lucide-react';
import { buildApiUrl } from '@/lib/api-client';

interface StudentResultItem {
  id: string;
  name: string;
  exam: string;
  rank: string;
  year: number;
  display_order: number;
}

/**
 * Slim "Student Success" band shown between the stats boxes and the class selector.
 * Uses the same admin-managed, consent-gated results API as StudentResultsSection:
 * nothing renders unless verified entries exist.
 */
export function StudentSuccessStrip() {
  const [results, setResults] = useState<StudentResultItem[]>([]);

  useEffect(() => {
    let active = true;
    fetch(buildApiUrl('/api/content/results/'))
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && Array.isArray(data)) setResults(data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  if (results.length === 0) return null;

  return (
    <section className="py-6 sm:py-8" aria-label="Student success">
      <div className="landing-wrap">
        <div className="flex items-center justify-center gap-2 mb-3 text-[11px] sm:text-xs font-extrabold uppercase tracking-widest text-amber-300">
          <Trophy className="w-3.5 h-3.5" />
          <span>Student Success</span>
        </div>
        <ul className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap sm:items-stretch sm:justify-center sm:gap-3">
          {results.map((item) => (
            <li
              key={item.id}
              className="flex min-w-0 items-center gap-2 rounded-xl border border-amber-500/25 bg-slate-950/60 px-2 py-1.5 sm:gap-2.5 sm:px-3 sm:py-2"
            >
              <span className="shrink-0 rounded-lg bg-amber-400 px-1.5 py-1 text-[11px] sm:px-2 sm:text-xs font-black text-slate-950 whitespace-nowrap">
                {item.rank}
              </span>
              <span className="min-w-0 leading-tight">
                <span className="block truncate text-xs sm:text-sm font-bold text-white">{item.name}</span>
                <span className="block truncate text-[10px] sm:text-[11px] text-slate-400">
                  {item.exam} · {item.year}
                </span>
              </span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

export default StudentSuccessStrip;
