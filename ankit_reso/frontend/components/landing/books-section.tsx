'use client';

import React, { useEffect, useState } from 'react';
import { buildApiUrl } from '@/lib/api-client';
import {
  LandingBooksShowcase,
  LandingShowcasePackage,
  LandingShowcaseSettingsData,
} from '@/components/landing/LandingBooksShowcase';

interface LandingShowcasePayload extends LandingShowcaseSettingsData {
  packages: LandingShowcasePackage[];
}

export const BooksSection: React.FC = () => {
  const [showcase, setShowcase] = useState<LandingShowcasePayload | null>(null);

  useEffect(() => {
    let active = true;
    async function loadShowcase() {
      try {
        const res = await fetch(buildApiUrl('/api/books/landing-showcase/'), {
          cache: 'no-store',
        });
        if (!res.ok) return;
        const data: LandingShowcasePayload = await res.json();
        if (active) {
          setShowcase(data);
        }
      } catch (err) {
        console.warn('Failed to load landing books showcase:', err);
      }
    }
    loadShowcase();
    return () => {
      active = false;
    };
  }, []);

  if (!showcase || !showcase.is_enabled || !Array.isArray(showcase.packages) || showcase.packages.length === 0) {
    return null;
  }

  return (
    <LandingBooksShowcase
      settings={{
        is_enabled: showcase.is_enabled,
        badge: showcase.badge,
        heading: showcase.heading,
        description: showcase.description,
        cta_label: showcase.cta_label,
        cta_url: showcase.cta_url,
      }}
      packages={showcase.packages}
    />
  );
};
