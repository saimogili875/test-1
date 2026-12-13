'use client';

import React, { useEffect, useState } from 'react';
import { buildApiUrl } from '@/lib/api-client';
import {
  HomeCourseClassData,
  HomeCoursesSettingsData,
  HomeCoursesShowcase,
} from '@/components/landing/HomeCoursesShowcase';

interface HomeCoursesApiResponse {
  settings: HomeCoursesSettingsData;
  classes: HomeCourseClassData[];
}

export function CoursesSection() {
  const [data, setData] = useState<HomeCoursesApiResponse | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [initialSlug, setInitialSlug] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const q = new URLSearchParams(window.location.search).get('class');
      if (q) setInitialSlug(q.trim());
    }
  }, []);

  useEffect(() => {
    let active = true;
    fetch(buildApiUrl('/api/home-courses/'), { cache: 'no-store' })
      .then((res) => (res.ok ? res.json() : null))
      .then((payload: HomeCoursesApiResponse | null) => {
        if (active && payload && payload.settings && Array.isArray(payload.classes)) {
          setData(payload);
        }
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoaded(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const hasContent = !!data && data.settings.is_enabled && data.classes.length > 0;

  // The section is rendered while loading, so "#courses" links exist on first paint.
  // Once content arrives, jump to it if the visitor came in via /#courses.
  useEffect(() => {
    if (loaded && hasContent && typeof window !== 'undefined' && window.location.hash === '#courses') {
      document.getElementById('courses')?.scrollIntoView({ block: 'start' });
    }
  }, [loaded, hasContent]);

  // Loaded but nothing to show: keep a zero-height anchor so links don't break or leave a gap.
  if (loaded && !hasContent) {
    return <div id="courses" aria-hidden="true" />;
  }

  if (!data || !hasContent) {
    return (
      <section
        className="landing-section courses-section scroll-mt-24"
        id="courses"
        aria-label="Select Your Class"
        aria-busy="true"
        style={{ minHeight: '70vh' }}
      />
    );
  }

  return (
    <section className="landing-section courses-section scroll-mt-24" id="courses" aria-label="Select Your Class">
      <div className="landing-wrap">
        <HomeCoursesShowcase
          settings={data.settings}
          classes={data.classes}
          initialSlug={initialSlug}
        />
      </div>
    </section>
  );
}

export default CoursesSection;
