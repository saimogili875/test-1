'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import Image from 'next/image';
import { useParams } from 'next/navigation';
import {
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  ChevronRight,
  Download,
  Loader2,
  Package,
  ShieldCheck,
} from 'lucide-react';
import { BookItem, BookPurchaseModal } from '@/components/books/BookPurchaseModal';
import { buildApiUrl } from '@/lib/api-client';
import { getBookCoverImage } from '@/lib/book-covers';

interface BookPackageDetail {
  id: number | string;
  slug: string;
  title: string;
  description: string;
  cover_image: string;
  package_price: string | number;
  gst_percent: string | number;
  includes: string[];
  original_total: string | number;
  savings_amount: string | number;
  savings_percent: number;
  book_count: number;
  books: BookItem[];
}

export default function BookPackageDetailPage() {
  const params = useParams();
  const slug = params?.slug as string;

  const [pkg, setPkg] = useState<BookPackageDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showCheckout, setShowCheckout] = useState(false);

  useEffect(() => {
    if (!slug) return;
    let active = true;
    async function loadPackage() {
      try {
        setLoading(true);
        setError(null);
        const res = await fetch(buildApiUrl(`/api/books/packages/${slug}/`), { cache: 'no-store' });
        if (!res.ok) {
          throw new Error('Book package not found.');
        }
        const data = await res.json();
        if (active) setPkg(data);
      } catch (err: unknown) {
        if (active) setError(err instanceof Error ? err.message : 'Failed to load package.');
      } finally {
        if (active) setLoading(false);
      }
    }
    loadPackage();
    return () => {
      active = false;
    };
  }, [slug]);

  if (loading) {
    return (
      <div className="min-h-screen bg-[#070B14] flex flex-col items-center justify-center p-4 text-white">
        <Loader2 className="w-8 h-8 animate-spin text-amber-400 mb-3" />
        <p className="text-xs text-slate-400">Loading package details...</p>
      </div>
    );
  }

  if (error || !pkg) {
    return (
      <div className="min-h-screen bg-[#070B14] flex flex-col items-center justify-center p-4 text-white">
        <div className="p-8 max-w-md w-full bg-slate-900 border border-slate-800 rounded-3xl text-center space-y-4">
          <Package className="w-12 h-12 text-amber-400 mx-auto" />
          <h1 className="text-xl font-bold">Package Not Found</h1>
          <p className="text-xs text-slate-400">{error || 'This book bundle is unavailable.'}</p>
          <Link
            href="/books"
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold bg-amber-400 text-slate-950 hover:bg-amber-300"
          >
            <ArrowLeft className="w-4 h-4" /> Back to Books
          </Link>
        </div>
      </div>
    );
  }

  const pkgPrice = Number(pkg.package_price || 0);
  const origTotal = Number(pkg.original_total || 0);
  const savingsAmt = Number(pkg.savings_amount || 0);

  return (
    <div className="min-h-screen bg-[#070B14] text-slate-100 pb-20">
      <div className="max-w-6xl mx-auto px-4 sm:px-8 pt-8 space-y-10">
        <Link
          href="/books"
          className="inline-flex items-center gap-2 text-xs font-bold text-slate-400 hover:text-amber-300 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" /> Back to All Publications
        </Link>

        {/* Hero Summary */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          <div className="lg:col-span-5 rounded-3xl overflow-hidden bg-slate-900 border border-slate-800 aspect-[4/3] relative">
            {pkg.cover_image ? (
              <Image src={pkg.cover_image} alt={pkg.title} fill unoptimized className="object-cover" />
            ) : (
              <div className="w-full h-full flex flex-col items-center justify-center bg-gradient-to-br from-indigo-950 to-slate-900 text-amber-400 p-6">
                <Package className="w-14 h-14 mb-3" />
                <span className="text-sm font-bold text-slate-200">{pkg.book_count} Digital Books Included</span>
              </div>
            )}
            {pkg.savings_percent > 0 && (
              <span className="absolute top-4 right-4 px-3 py-1 rounded-full text-xs font-black bg-emerald-500 text-slate-950">
                SAVE {pkg.savings_percent}%
              </span>
            )}
          </div>

          <div className="lg:col-span-7 space-y-6">
            <div className="space-y-3">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-bold bg-amber-500/10 text-amber-300 border border-amber-500/30">
                <Package className="w-3.5 h-3.5" /> Digital Book Package ({pkg.book_count} Books)
              </span>
              <h1 className="text-2xl sm:text-4xl font-black text-white tracking-tight">{pkg.title}</h1>
              {pkg.description && (
                <p className="text-sm text-slate-300 leading-relaxed">{pkg.description}</p>
              )}
            </div>

            {pkg.includes && pkg.includes.length > 0 && (
              <div className="p-5 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-2.5">
                <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400">What&apos;s Included</h2>
                <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {pkg.includes.map((inc, idx) => (
                    <li key={idx} className="flex items-start gap-2 text-xs text-slate-200">
                      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                      <span>{inc}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="p-6 rounded-3xl bg-[#0B1120] border border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <div className="text-[11px] uppercase tracking-wider font-bold text-slate-400">Bundle Price</div>
                <div className="flex items-baseline gap-2.5 mt-1">
                  <span className="text-3xl font-black text-white">₹{pkgPrice}</span>
                  {origTotal > pkgPrice && (
                    <span className="text-sm text-slate-500 line-through">₹{origTotal}</span>
                  )}
                  {savingsAmt > 0 && (
                    <span className="text-xs font-bold text-emerald-400">You save ₹{savingsAmt}</span>
                  )}
                </div>
                <p className="text-[11px] text-slate-400 mt-1 flex items-center gap-1.5">
                  <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" /> Instant digital PDF access to all {pkg.book_count} books (+{Number(pkg.gst_percent || 18)}% GST)
                </p>
              </div>

              <button
                type="button"
                onClick={() => setShowCheckout(true)}
                disabled={pkg.books.length === 0}
                className="px-6 py-3.5 rounded-2xl font-black text-sm bg-amber-400 hover:bg-amber-300 disabled:opacity-50 text-slate-950 transition-colors inline-flex items-center justify-center gap-2 shrink-0 cursor-pointer"
              >
                <Download className="w-4 h-4" /> Buy Package Now
              </button>
            </div>
          </div>
        </div>

        {/* Included Books List */}
        <div className="space-y-4">
          <h2 className="text-xl font-black text-white">Books Included in This Package</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {pkg.books.map((book, idx) => {
              const cover = getBookCoverImage(book);
              return (
                <Link
                  key={book.slug || book.id || idx}
                  href={`/books/${book.slug}`}
                  className="p-4 rounded-2xl bg-[#0B1120] border border-slate-800 hover:border-indigo-500/50 transition-all flex items-center gap-4 group"
                >
                  <div className="w-16 h-20 rounded-xl bg-slate-900 border border-slate-800 overflow-hidden relative shrink-0 flex items-center justify-center">
                    {cover ? (
                      <Image src={cover} alt={book.title} fill unoptimized className="object-cover" />
                    ) : (
                      <BookOpen className="w-6 h-6 text-slate-600" />
                    )}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-[10px] font-bold uppercase tracking-wider text-indigo-400">
                      {book.class_label || 'Book'}
                    </div>
                    <h3 className="text-sm font-bold text-white group-hover:text-amber-300 transition-colors truncate">
                      {book.title}
                    </h3>
                    <div className="text-xs text-slate-400 mt-1">
                      Individual Digital Price: <span className="text-slate-200 font-semibold">₹{Number(book.digital_price || 0)}</span>
                    </div>
                  </div>
                  <ChevronRight className="w-4 h-4 text-slate-500 group-hover:text-amber-300 shrink-0" />
                </Link>
              );
            })}
          </div>
        </div>
      </div>

      {showCheckout && (
        <BookPurchaseModal
          book={{
            id: String(pkg.id),
            slug: pkg.slug,
            title: pkg.title,
            badge: `${pkg.book_count} Books Bundle`,
            digital_price: pkg.package_price,
            gst_percent: pkg.gst_percent,
          }}
          initialFormat="DIGITAL"
          isPackage
          packageBooks={pkg.books.map((b) => ({
            slug: b.slug || String(b.id),
            title: b.title,
          }))}
          onClose={() => setShowCheckout(false)}
        />
      )}
    </div>
  );
}
