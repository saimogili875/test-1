'use client';

import React from 'react';
import Image from 'next/image';
import Link from 'next/link';
import {
  ArrowRight,
  CheckCircle2,
  Package,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';

import { getShowcaseCardGridClass } from '@/lib/landing-showcase-grid';

export interface LandingShowcasePackage {
  id: string;
  slug: string;
  title: string;
  description?: string;
  cover_image?: string;
  package_price: string | number;
  original_total?: string | number;
  savings_amount?: string | number;
  savings_percent?: number;
  book_count?: number;
  includes?: string[];
}

export interface LandingShowcaseSettingsData {
  is_enabled: boolean;
  badge: string;
  heading: string;
  description: string;
  cta_label: string;
  cta_url: string;
}

interface LandingBooksShowcaseProps {
  settings: LandingShowcaseSettingsData;
  packages: LandingShowcasePackage[];
  previewMode?: 'desktop' | 'mobile';
}

export const LandingBooksShowcase: React.FC<LandingBooksShowcaseProps> = ({
  settings,
  packages,
  previewMode,
}) => {
  const forceMobile = previewMode === 'mobile';
  const isPreview = Boolean(previewMode);

  if (!settings.is_enabled || packages.length === 0) {
    return null;
  }

  return (
    <section
      className="landing-section books-section"
      id={isPreview ? undefined : 'books'}
      aria-label={settings.heading || 'Official Publications'}
    >
      <div className="landing-wrap">
        {settings.badge && (
          <div className="section-tag center">
            <Sparkles className="w-3.5 h-3.5 inline mr-1 text-amber-400" />
            {settings.badge}
          </div>
        )}

        {settings.heading && <h2>{settings.heading}</h2>}

        {settings.description && (
          <p className="section-subtitle">{settings.description}</p>
        )}

        <div
          className={`grid gap-8 max-w-4xl mx-auto mt-10 ${
            forceMobile ? 'grid-cols-1' : 'grid-cols-1 md:grid-cols-2'
          }`}
        >
          {packages.map((pkg, idx) => {
            const pkgPrice = Number(pkg.package_price || 0);
            const originalTotal = Number(pkg.original_total || 0);
            const savingsPercent =
              typeof pkg.savings_percent === 'number'
                ? pkg.savings_percent
                : originalTotal > pkgPrice && originalTotal > 0
                  ? Math.round(((originalTotal - pkgPrice) / originalTotal) * 100)
                  : 0;
            const spanClass = getShowcaseCardGridClass(idx, packages.length, forceMobile);
            const isStretchedOdd = !forceMobile && packages.length % 2 === 1 && idx === packages.length - 1;
            const includesList = Array.isArray(pkg.includes) ? pkg.includes : [];

            return (
              <Link
                key={pkg.id || pkg.slug}
                href={`/books/package/${pkg.slug}`}
                onClick={(e) => {
                  if (isPreview) e.preventDefault();
                }}
                className={`group relative rounded-3xl bg-[#0B1120] border border-slate-800 hover:border-indigo-500/50 hover:shadow-2xl hover:shadow-indigo-950/40 transition-all duration-300 flex flex-col justify-between overflow-hidden shadow-xl ${
                  isStretchedOdd ? 'md:flex-row' : ''
                } ${spanClass}`}
              >
                {/* Cover Area */}
                <div
                  className={`relative pt-6 pb-4 px-5 bg-gradient-to-b from-slate-950 to-[#0B1120] flex items-center justify-center border-b border-slate-800/60 overflow-hidden ${
                    isStretchedOdd ? 'md:w-72 md:shrink-0 md:border-b-0 md:border-r' : ''
                  }`}
                >
                  <div className="absolute top-3 left-3 z-20 flex flex-col gap-1 items-start">
                    {savingsPercent > 0 && (
                      <span className="px-2 py-0.5 rounded text-[10px] font-black uppercase tracking-wider bg-emerald-500 text-slate-950 shadow-md">
                        ↓ {savingsPercent}% OFF
                      </span>
                    )}
                    {typeof pkg.book_count === 'number' && pkg.book_count > 0 && (
                      <span className="px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                        {pkg.book_count} {pkg.book_count === 1 ? 'Book' : 'Books'}
                      </span>
                    )}
                  </div>

                  <div className="relative aspect-[3/4] w-full max-w-[180px] rounded-xl overflow-hidden shadow-2xl transition-transform duration-500 group-hover:scale-105 group-hover:-translate-y-1 bg-slate-950 flex items-center justify-center">
                    {pkg.cover_image ? (
                      <Image
                        src={pkg.cover_image}
                        alt={pkg.title}
                        fill
                        unoptimized
                        className="object-cover object-top"
                        sizes="(max-width: 768px) 100vw, 25vw"
                      />
                    ) : (
                      <Package className="w-10 h-10 text-slate-600" />
                    )}
                  </div>
                </div>

                {/* Body & Footer */}
                <div className="flex-1 flex flex-col justify-between p-5 gap-4">
                  <div className="space-y-3">
                    <h3 className="text-base sm:text-lg font-bold text-white group-hover:text-indigo-300 transition-colors leading-snug line-clamp-2">
                      {pkg.title}
                    </h3>

                    {includesList.length > 0 && (
                      <ul className="space-y-1.5 pt-2 border-t border-slate-800/60">
                        {includesList.map((item, itemIdx) => (
                          <li
                            key={itemIdx}
                            className="flex items-start gap-2 text-xs text-slate-300"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                            <span>{item}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div className="p-3 rounded-xl bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-3">
                    <div className="flex items-baseline gap-2 flex-wrap">
                      <span className="text-lg font-extrabold text-white">
                        ₹{pkgPrice.toFixed(0)}
                      </span>
                      {originalTotal > pkgPrice && (
                        <span className="text-xs text-slate-500 line-through">
                          ₹{originalTotal.toFixed(0)}
                        </span>
                      )}
                      {savingsPercent > 0 && (
                        <span className="text-[11px] font-bold text-emerald-400">
                          Save {savingsPercent}%
                        </span>
                      )}
                    </div>
                    <span className="inline-flex items-center gap-1 text-xs font-bold text-amber-300 group-hover:translate-x-0.5 transition-transform shrink-0">
                      Open <ArrowRight className="w-3.5 h-3.5" />
                    </span>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>

        {settings.cta_label && settings.cta_url && (
          <div className="mt-12 text-center">
            <Link
              href={settings.cta_url}
              onClick={(e) => {
                if (isPreview) e.preventDefault();
              }}
              className="inline-flex items-center gap-2.5 px-7 py-4 rounded-2xl font-bold text-xs sm:text-sm bg-gradient-to-r from-indigo-950 via-slate-900 to-indigo-950 border border-indigo-500/40 hover:border-amber-400 text-white hover:text-amber-300 transition-all shadow-xl hover:shadow-indigo-950/50 group"
            >
              <span>{settings.cta_label}</span>
              <ArrowRight className="w-4 h-4 text-amber-400 group-hover:translate-x-1.5 transition-transform" />
            </Link>
            <div className="flex items-center justify-center gap-2 mt-3.5 text-xs text-slate-400">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
              <span>Instant guest checkout via Razorpay • UPI, Cards, Netbanking • Official GST Invoice</span>
            </div>
          </div>
        )}
      </div>
    </section>
  );
};
