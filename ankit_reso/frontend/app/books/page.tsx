'use client';

import React, { useState, useEffect, useMemo, useRef } from 'react';
import Link from 'next/link';
import Image from 'next/image';
import { 
  BookOpen, 
  Download, 
  Truck, 
  CheckCircle2, 
  Sparkles, 
  ShieldCheck, 
  ArrowLeft,
  Star,
  Search,
  Layers,
  GraduationCap,
  Share2,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Mail,
  MessageCircle,
  Send,
  AlertCircle,
  RefreshCw,
  Package,
} from 'lucide-react';
import {
  BookPurchaseModal,
  BookItem,
  getBookShortAlias,
  isBookMatch
} from '@/components/books/BookPurchaseModal';
import { getBookCoverImage } from '@/lib/book-covers';
import { buildApiUrl } from '@/lib/api-client';
import {
  buildClassShareLinks,
  buildClassShareUrl,
  resolveTargetClassSlug,
  splitBooksIntoRowsAndAvailable,
} from '@/lib/books-rows';

const OFFICIAL_BOOKS: BookItem[] = [
  {
    id: 'cbse-10-pyq-mathematics',
    slug: 'cbse-10-pyq-mathematics',
    title: "CBSE Class X — Chapter-Wise Previous Years' Questions (Mathematics)",
    subtitle: 'Past 10 Years Chapter-Wise Solved Questions with IITian Pedagogical Insights',
    class_label: 'CBSE Class X',
    badge: 'Official PYQ',
    digital_price: 299,
    hardcopy_price: 399,
    original_price: 499,
    gst_percent: 18,
    cover_image: '/images/books/cbse-10-pyq-mathematics.jpg',
    highlights: [
      '10+ Years of chapter-wise CBSE official board questions',
      'Official CBSE marking scheme step-by-step point presentation',
      'High-weightage recurring question trend analysis',
      'Authored by Ankit Kumar Sir (B.Tech Mechanical, IIT Kharagpur, 2019)',
    ],
  },
  {
    id: 'cbse-10-mathematics-complete',
    slug: 'cbse-10-mathematics-complete',
    title: 'Mathematics Complete Syllabus — Class X',
    subtitle: 'Best School Book Across India — Comprehensive Theory, Proofs & Graded Problems',
    class_label: 'CBSE Class X',
    badge: 'Best School Book',
    digital_price: 299,
    hardcopy_price: 399,
    original_price: 499,
    gst_percent: 18,
    cover_image: '/images/books/cbse-10-mathematics-complete.jpg',
    highlights: [
      'Complete NCERT & CBSE board syllabus with deep conceptual derivations',
      'Over 1,500+ solved examples, graded practice problems & theorems',
      'Special board exam presentation tips to avoid common step mistakes',
      'Authored by Ankit Kumar Sir (B.Tech Mechanical, IIT Kharagpur, 2019)',
    ],
  },
  {
    id: 'cbse-10-mental-ability-reasoning',
    slug: 'cbse-10-mental-ability-reasoning',
    title: 'Mental Ability & Logical Reasoning — Class X',
    subtitle: 'Verbal, Non-Verbal, Numerical & Analytical Critical Thinking',
    class_label: 'CBSE Class X',
    badge: 'Olympiad & NTSE',
    digital_price: 299,
    hardcopy_price: 399,
    original_price: 499,
    gst_percent: 18,
    cover_image: '/images/books/cbse-10-mental-ability-reasoning.jpg',
    highlights: [
      'Verbal & Non-Verbal reasoning patterns with visual mental models',
      'Numerical ability shortcuts and speed math techniques',
      'Targeted for NTSE, Olympiads, and early competitive aptitude tests',
      'Authored by Ankit Kumar Sir (B.Tech Mechanical, IIT Kharagpur, 2019)',
    ],
  },
  {
    id: 'cbse-10-advanced-question-bank',
    slug: 'cbse-10-advanced-question-bank',
    title: 'Advanced Level Question Bank — Mathematics Complete Syllabus',
    subtitle: 'Class X to Early JEE Advanced Bridge Mastery',
    class_label: 'CBSE Class X',
    badge: 'JEE Foundation',
    digital_price: 299,
    hardcopy_price: 399,
    original_price: 499,
    gst_percent: 18,
    cover_image: '/images/books/cbse-10-advanced-question-bank.jpg',
    highlights: [
      'Over 1,200+ advanced non-routine problems extending Class X to JEE',
      'Multi-concept problems bridging Algebra, Geometry & Trigonometry',
      'Detailed analytical and graphical step-by-step solutions',
      'Authored by Ankit Kumar Sir (B.Tech Mechanical, IIT Kharagpur, 2019)',
    ],
  },
  {
    id: 'adv-prob-math',
    slug: 'adv-prob-math',
    title: 'Advanced Problem Book in Mathematics',
    subtitle: 'For JEE Advanced & Olympiad Aspirants',
    class_label: 'JEE Advanced',
    badge: 'JEE Elite',
    digital_price: 299,
    hardcopy_price: 399,
    original_price: 599,
    gst_percent: 18,
    cover_image: '/images/books/cbse-10-advanced-question-bank.jpg',
    highlights: [
      'Targeted for JEE Advanced Top rank aspirants',
      'Non-routine problems bridging Calculus, Algebra & Coordinate Geometry',
      'Multiple solution techniques: analytical, graphical, and elegant shortcuts',
      'Detailed analytical problem breakdowns with IIT Kharagpur pedagogical rigor',
    ],
  },
];

export interface BookPackageItemData {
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

export default function BooksPage() {
  const [books, setBooks] = useState<BookItem[]>([]);
  const [packages, setPackages] = useState<BookPackageItemData[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [selectedClass, setSelectedClass] = useState<string>('all');
  const [selectedType, setSelectedType] = useState<string>('all');
  const [sortBy, setSortBy] = useState<'featured' | 'price-low' | 'price-high' | 'discount'>('featured');
  const [searchQuery, setSearchQuery] = useState('');
  const [activeModalBook, setActiveModalBook] = useState<BookItem | null>(null);
  const [activeModalPackage, setActiveModalPackage] = useState<BookPackageItemData | null>(null);
  const [modalFormat, setModalFormat] = useState<'DIGITAL' | 'HARDCOPY'>('DIGITAL');
  const [highlightedAlias, setHighlightedAlias] = useState<string | null>(null);
  const [highlightedClassSlug, setHighlightedClassSlug] = useState<string | null>(null);
  const [copiedSlug, setCopiedSlug] = useState<string | null>(null);
  const [openShareClassSlug, setOpenShareClassSlug] = useState<string | null>(null);
  const [copiedClassSlug, setCopiedClassSlug] = useState<string | null>(null);
  const isSharingInProgress = useRef(false);
  const isClassSharingLocked = useRef(false);
  const rowScrollRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const sharePopoverRef = useRef<HTMLDivElement | null>(null);

  // Check URL hash (#advanced-10, #pyq-10, #book-<slug>) or query param (?b=..., ?book=...) to auto-scroll & light up in gold
  useEffect(() => {
    function checkHighlight() {
      if (typeof window === 'undefined') return;
      let target = '';
      const hash = window.location.hash;
      if (hash) {
        target = hash.replace(/^#book-/, '').replace(/^#/, '').trim();
      }
      if (!target) {
        const urlParams = new URLSearchParams(window.location.search);
        const qBook = urlParams.get('b') || urlParams.get('book');
        if (qBook) target = qBook.trim();
      }

      if (target) {
        const matched = books.find((b) => isBookMatch(b, target));
        if (matched) {
          const alias = getBookShortAlias(matched);
          setHighlightedAlias(alias);
          setTimeout(() => {
            const el = document.getElementById(`book-${alias}`) || 
                       document.getElementById(`book-${matched.slug}`) || 
                       document.getElementById(alias);
            if (el) {
              el.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
          }, 350);
        }
      }
    }

    checkHighlight();
    window.addEventListener('hashchange', checkHighlight);
    return () => window.removeEventListener('hashchange', checkHighlight);
  }, [books]);

  /**
   * Clean, debounced single-copy share handler
   */
  const handleShareBook = async (e: React.MouseEvent, book: BookItem) => {
    e.preventDefault();
    e.stopPropagation();

    if (isSharingInProgress.current) return;
    isSharingInProgress.current = true;
    setTimeout(() => {
      isSharingInProgress.current = false;
    }, 1200);

    if (typeof window === 'undefined') return;
    const origin = window.location.origin;
    const shortAlias = getBookShortAlias(book);
    const shareUrl = `${origin}/books#${shortAlias}`;

    const isMobile = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || '');

    if (isMobile && typeof navigator.share === 'function') {
      try {
        await navigator.share({
          title: `${book.title} | Adept Eduverse`,
          url: shareUrl,
        });
        setCopiedSlug(shortAlias);
        setTimeout(() => setCopiedSlug(null), 3000);
        return;
      } catch (err: unknown) {
        if (err instanceof Error && err.name === 'AbortError') {
          return;
        }
      }
    }

    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(shareUrl);
      } else {
        const textArea = document.createElement('textarea');
        textArea.value = shareUrl;
        textArea.style.position = 'fixed';
        textArea.style.opacity = '0';
        document.body.appendChild(textArea);
        textArea.focus();
        textArea.select();
        document.execCommand('copy');
        document.body.removeChild(textArea);
      }
      setCopiedSlug(shortAlias);
      setTimeout(() => setCopiedSlug(null), 3000);
    } catch {
      prompt('Copy this short link:', shareUrl);
    }
  };

  const loadBooks = React.useCallback(async () => {
    setIsLoading(true);
    setFetchError(null);
    try {
      const [booksRes, pkgRes] = await Promise.all([
        fetch(buildApiUrl('/api/books/'), { cache: 'no-store' }),
        fetch(buildApiUrl('/api/books/packages/'), { cache: 'no-store' }).catch(() => null),
      ]);
      if (!booksRes.ok) {
        throw new Error(`HTTP ${booksRes.status}`);
      }
      const data = await booksRes.json();
      const items: BookItem[] = Array.isArray(data) ? data : (data.results || []);
      const sanitized = items
        .filter((b) => b.slug !== 'adv-qb-10' && b.slug !== 'pyq-cbse-10')
        .map((b) => ({
          ...b,
          cover_image: getBookCoverImage(b),
        }));
      setBooks(sanitized);

      if (pkgRes && pkgRes.ok) {
        const pkgData = await pkgRes.json();
        setPackages(Array.isArray(pkgData) ? pkgData : (pkgData.results || []));
      } else {
        setPackages([]);
      }
    } catch (err) {
      console.warn('Using seeded books catalog fallback:', err);
      setFetchError('Could not refresh live catalog; showing official fallback titles.');
      setBooks(OFFICIAL_BOOKS);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadBooks();
  }, [loadBooks]);

  const typeSearchBooks = useMemo(() => {
    return books.filter((b) => {
      const label = (b as { class_label?: string }).class_label || '';
      const titleAndSub = `${b.title} ${b.subtitle || ''} ${label}`.toLowerCase();
      const slug = (b.slug || '').toLowerCase();

      // Type filter
      if (selectedType !== 'all') {
        if (selectedType === 'pyq' && !slug.includes('pyq') && !titleAndSub.includes('pyq') && !titleAndSub.includes('previous years')) {
          return false;
        }
        if (selectedType === 'textbook' && !slug.includes('complete') && !titleAndSub.includes('textbook') && !titleAndSub.includes('complete syllabus')) {
          return false;
        }
        if (selectedType === 'reasoning' && !slug.includes('reasoning') && !slug.includes('mental-ability') && !titleAndSub.includes('reasoning')) {
          return false;
        }
        if (selectedType === 'question-bank' && !slug.includes('question-bank') && !slug.includes('adv-prob') && !titleAndSub.includes('question bank')) {
          return false;
        }
      }

      // Search filter
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim();
        return titleAndSub.includes(q);
      }

      return true;
    });
  }, [books, selectedType, searchQuery]);

  const { classRows, availableBooks } = useMemo(() => {
    return splitBooksIntoRowsAndAvailable(typeSearchBooks, sortBy);
  }, [typeSearchBooks, sortBy]);

  const visibleClassRows = useMemo(() => {
    if (selectedClass === 'all') return classRows;
    return classRows.filter((row) => row.slug === selectedClass);
  }, [classRows, selectedClass]);

  const showAvailableSection = selectedClass === 'all' && availableBooks.length > 0;

  // Handle ?class=<slug> deep-link scroll & brief highlight
  useEffect(() => {
    if (isLoading || typeof window === 'undefined' || classRows.length === 0) return;
    const rawClass = new URLSearchParams(window.location.search).get('class');
    const matchedSlug = resolveTargetClassSlug(classRows, rawClass);
    if (!matchedSlug) return;

    setHighlightedClassSlug(matchedSlug);
    const scrollTimer = setTimeout(() => {
      document.getElementById(`class-row-${matchedSlug}`)?.scrollIntoView({
        behavior: 'smooth',
        block: 'center',
      });
    }, 250);
    const clearTimer = setTimeout(() => {
      setHighlightedClassSlug((curr) => (curr === matchedSlug ? null : curr));
    }, 3200);
    return () => {
      clearTimeout(scrollTimer);
      clearTimeout(clearTimer);
    };
  }, [isLoading, classRows]);

  // Close class share popover on outside click or Escape
  useEffect(() => {
    if (!openShareClassSlug) return;
    const onPointerDown = (e: MouseEvent) => {
      if (sharePopoverRef.current && !sharePopoverRef.current.contains(e.target as Node)) {
        setOpenShareClassSlug(null);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpenShareClassSlug(null);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [openShareClassSlug]);

  const handleClassShareClick = async (classSlug: string, className: string) => {
    if (isClassSharingLocked.current) return;
    isClassSharingLocked.current = true;
    setTimeout(() => {
      isClassSharingLocked.current = false;
    }, 1000);

    if (typeof window === 'undefined') return;
    const shareUrl = buildClassShareUrl(window.location.origin, classSlug);
    const isMobile = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || '');

    if (isMobile && typeof navigator.share === 'function') {
      try {
        await navigator.share({
          title: `${className} Books | Adept Eduverse`,
          url: shareUrl,
        });
        return;
      } catch (err: unknown) {
        if (err instanceof Error && err.name === 'AbortError') {
          return;
        }
      }
    }

    setOpenShareClassSlug((prev) => (prev === classSlug ? null : classSlug));
  };

  const handleCopyClassLink = async (classSlug: string) => {
    if (typeof window === 'undefined') return;
    const shareUrl = buildClassShareUrl(window.location.origin, classSlug);
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(shareUrl);
      } else {
        const textArea = document.createElement('textarea');
        textArea.value = shareUrl;
        textArea.style.position = 'fixed';
        textArea.style.opacity = '0';
        document.body.appendChild(textArea);
        textArea.focus();
        textArea.select();
        document.execCommand('copy');
        document.body.removeChild(textArea);
      }
      setCopiedClassSlug(classSlug);
      setTimeout(() => setCopiedClassSlug((curr) => (curr === classSlug ? null : curr)), 2000);
    } catch {
      // Fallback ignored if clipboard blocked
    }
  };

  const handleOpenModal = (book: BookItem, format: 'DIGITAL' | 'HARDCOPY') => {
    setActiveModalBook(book);
    setModalFormat(format);
  };

  return (
    <div className="min-h-screen overflow-x-hidden bg-[#070B14] text-slate-100 selection:bg-indigo-500 selection:text-white">
      {/* ====================================================================
           TOP NAV BAR
           ==================================================================== */}
      <header className="sticky top-0 z-40 bg-[#070B14]/95 backdrop-blur-md border-b border-slate-800/80 px-4 sm:px-8 py-3.5">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <Link href="/" className="flex items-center gap-2.5 text-slate-300 hover:text-white text-xs font-semibold transition-colors">
            <ArrowLeft className="w-4 h-4" /> Back to Home
          </Link>
          <div className="flex items-center gap-3">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <ShieldCheck className="w-3.5 h-3.5" /> Official Book Store • No Login Required
            </span>
          </div>
        </div>
      </header>

      {/* ====================================================================
           HERO BANNER
           ==================================================================== */}
      <section className="relative overflow-hidden pt-10 pb-12 sm:pt-16 sm:pb-16 border-b border-slate-800/60 bg-gradient-to-b from-[#0B1120] to-[#070B14]">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_top,_var(--tw-gradient-stops))] from-indigo-900/20 via-transparent to-transparent pointer-events-none" />
        
        <div className="max-w-7xl mx-auto px-4 sm:px-8 relative z-10 text-center">
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full text-xs font-bold uppercase tracking-wider bg-indigo-500/10 text-indigo-300 border border-indigo-500/30 mb-4">
            <Sparkles className="w-3.5 h-3.5 text-amber-400" /> Official Adept Eduverse Publications
          </div>

          <h1 className="text-3xl sm:text-4xl lg:text-5xl font-black tracking-tight text-white max-w-4xl mx-auto leading-tight">
            Study Books &amp; Problem Banks by{' '}
            <span className="text-transparent bg-clip-text bg-gradient-to-r from-amber-300 via-amber-200 to-amber-400">
              Ankit Kumar Sir
            </span>
          </h1>

          <p className="mt-4 text-sm sm:text-base text-slate-300 max-w-2xl mx-auto leading-relaxed">
            Written and solved by <strong>IIT Kharagpur Alumnus Ankit Sir</strong>. Choose instant <strong>Digital PDF access</strong> or order the printed <strong>Physical Book delivered</strong> to your home with free tracking.
          </p>

          {/* Quick Metrics Bar */}
          <div className="mt-8 grid grid-cols-2 sm:grid-cols-4 gap-3 max-w-3xl mx-auto">
            <div className="p-3 rounded-2xl bg-slate-900/80 border border-slate-800 backdrop-blur-sm">
              <div className="text-base sm:text-lg font-black text-amber-300">CBSE Class X</div>
              <div className="text-[11px] text-slate-400">Complete Board Series</div>
            </div>
            <div className="p-3 rounded-2xl bg-slate-900/80 border border-slate-800 backdrop-blur-sm">
              <div className="text-base sm:text-lg font-black text-emerald-400">10+ Years</div>
              <div className="text-[11px] text-slate-400">Official Solved PYQs</div>
            </div>
            <div className="p-3 rounded-2xl bg-slate-900/80 border border-slate-800 backdrop-blur-sm">
              <div className="text-base sm:text-lg font-black text-sky-400">Instant PDF</div>
              <div className="text-[11px] text-slate-400">Safe Digital Download</div>
            </div>
            <div className="p-3 rounded-2xl bg-slate-900/80 border border-slate-800 backdrop-blur-sm">
              <div className="text-base sm:text-lg font-black text-indigo-400">Pan-India</div>
              <div className="text-[11px] text-slate-400">Doorstep Delivery</div>
            </div>
          </div>

          {/* Filter Tabs & Search Controls */}
          <div className="mt-10 space-y-4 max-w-5xl mx-auto pt-6 border-t border-slate-800/80">
            {/* Row 1: Class Pills & Search */}
            <div className="flex flex-col sm:flex-row items-center justify-between gap-4">
              {/* Filter Pills */}
              <div className="inline-flex items-center p-1 rounded-2xl bg-slate-900/90 border border-slate-800 w-full sm:w-auto overflow-x-auto">
                <button
                  type="button"
                  onClick={() => setSelectedClass('all')}
                  className={`px-4 py-2 rounded-xl text-xs font-bold transition-all whitespace-nowrap shrink-0 ${
                    selectedClass === 'all'
                      ? 'bg-amber-400 text-slate-950 shadow-md'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  All Classes ({typeSearchBooks.length})
                </button>
                {classRows.map((row) => (
                  <button
                    key={row.slug}
                    type="button"
                    onClick={() => setSelectedClass(row.slug)}
                    className={`px-4 py-2 rounded-xl text-xs font-bold transition-all whitespace-nowrap shrink-0 flex items-center gap-1.5 ${
                      selectedClass === row.slug
                        ? 'bg-amber-400 text-slate-950 shadow-md'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <GraduationCap className="w-3.5 h-3.5" />
                    <span>{row.name} ({row.books.length})</span>
                  </button>
                ))}
              </div>

              {/* Search Input */}
              <div className="relative w-full sm:w-72">
                <Search className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search by title, chapter..."
                  className="w-full pl-10 pr-4 py-2 text-xs rounded-xl bg-slate-900/80 border border-slate-800 text-white placeholder-slate-500 focus:outline-none focus:border-amber-400 transition-colors"
                />
              </div>
            </div>

            {/* Row 2: Book Type Filter & Sort by Dropdown */}
            <div className="flex flex-col sm:flex-row items-center justify-between gap-3 text-xs">
              <div className="flex items-center gap-1.5 overflow-x-auto w-full sm:w-auto py-1">
                <span className="text-slate-500 font-semibold mr-1 text-[11px] shrink-0">Type:</span>
                {[
                  { id: 'all', label: 'All' },
                  { id: 'pyq', label: 'Past Solved PYQ' },
                  { id: 'textbook', label: 'Textbook' },
                  { id: 'question-bank', label: 'Question Bank' },
                  { id: 'reasoning', label: 'Mental Ability' },
                ].map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setSelectedType(t.id)}
                    className={`px-3 py-1 rounded-lg font-semibold transition-colors shrink-0 ${
                      selectedType === t.id
                        ? 'bg-indigo-600/30 text-indigo-300 border border-indigo-500/40'
                        : 'bg-slate-900/50 text-slate-400 hover:text-slate-200 border border-slate-800'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-2 self-end sm:self-auto shrink-0">
                <span className="text-slate-500 text-[11px]">Sort:</span>
                <select
                  value={sortBy}
                  onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setSortBy(e.target.value as 'featured' | 'price-low' | 'price-high' | 'discount')}
                  className="px-3 py-1 rounded-lg bg-slate-900/80 border border-slate-800 text-slate-300 text-xs focus:outline-none focus:border-amber-400"
                >
                  <option value="featured">Featured First</option>
                  <option value="price-low">Price: Low to High</option>
                  <option value="price-high">Price: High to Low</option>
                  <option value="discount">Biggest Discount</option>
                </select>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ====================================================================
           PACKAGES ROW (BETWEEN TYPE FILTERS AND CLASS ROWS)
           ==================================================================== */}
      {!isLoading && packages.length > 0 && (
        <section className="pt-10 pb-2 max-w-7xl mx-auto px-4 sm:px-8">
          <div className="flex items-center justify-between gap-3 mb-4">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-center justify-center text-amber-400">
                <Package className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-lg sm:text-xl font-black text-white tracking-tight">
                  Packages <span className="text-xs font-semibold text-slate-400 ml-1">({packages.length} {packages.length === 1 ? 'bundle' : 'bundles'})</span>
                </h2>
              </div>
            </div>
          </div>

          <div className="flex gap-5 overflow-x-auto snap-x snap-mandatory pb-3 scrollbar-thin">
            {packages.map((pkg) => {
              const pkgPrice = Number(pkg.package_price || 0);
              const origTotal = Number(pkg.original_total || 0);
              return (
                <div
                  key={`pkg-${pkg.slug}`}
                  className="w-[86vw] max-w-[350px] sm:w-[340px] shrink-0 snap-start rounded-3xl bg-[#0B1120] border border-slate-800 hover:border-amber-400/50 transition-all overflow-hidden flex flex-col shadow-xl"
                >
                  <Link href={`/books/package/${pkg.slug}`} className="block relative h-44 bg-slate-900 overflow-hidden">
                    {pkg.cover_image ? (
                      <Image
                        src={pkg.cover_image}
                        alt={pkg.title}
                        fill
                        unoptimized
                        className="object-cover"
                      />
                    ) : (
                      <div className="w-full h-full flex flex-col items-center justify-center bg-gradient-to-br from-indigo-950 to-slate-900 text-amber-400">
                        <Package className="w-10 h-10 mb-1.5" />
                        <span className="text-xs font-bold text-slate-300">{pkg.book_count} Books Bundle</span>
                      </div>
                    )}
                    {pkg.savings_percent > 0 && (
                      <span className="absolute top-3 right-3 px-2.5 py-1 rounded-full text-[11px] font-black bg-emerald-500 text-slate-950 shadow">
                        {pkg.savings_percent}% OFF
                      </span>
                    )}
                    <span className="absolute bottom-3 left-3 px-2.5 py-1 rounded-full text-[10px] font-bold bg-slate-950/80 text-amber-300 border border-amber-500/30">
                      {pkg.book_count} {pkg.book_count === 1 ? 'Book' : 'Books'} Included
                    </span>
                  </Link>

                  <div className="p-5 flex-1 flex flex-col justify-between space-y-4">
                    <div className="space-y-2.5">
                      <Link href={`/books/package/${pkg.slug}`} className="block">
                        <h3 className="text-base font-extrabold text-white hover:text-amber-300 transition-colors line-clamp-2">
                          {pkg.title}
                        </h3>
                      </Link>
                      {pkg.includes && pkg.includes.length > 0 && (
                        <ul className="space-y-1">
                          {pkg.includes.slice(0, 3).map((inc, idx) => (
                            <li key={idx} className="flex items-start gap-1.5 text-[11px] text-slate-300">
                              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                              <span className="line-clamp-1">{inc}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    <div className="pt-3 border-t border-slate-800/80 space-y-3">
                      <div className="flex items-baseline gap-2">
                        <span className="text-xl font-black text-white">₹{pkgPrice}</span>
                        {origTotal > pkgPrice && (
                          <span className="text-xs text-slate-500 line-through">₹{origTotal}</span>
                        )}
                        <span className="text-[10px] text-slate-400 ml-auto">Digital PDF Bundle</span>
                      </div>

                      <div className="grid grid-cols-2 gap-2">
                        <Link
                          href={`/books/package/${pkg.slug}`}
                          className="py-2.5 px-3 rounded-xl text-xs font-bold text-center border border-slate-700 text-slate-200 hover:bg-slate-800 transition-colors"
                        >
                          View Bundle
                        </Link>
                        <button
                          type="button"
                          onClick={() => setActiveModalPackage(pkg)}
                          className="py-2.5 px-3 rounded-xl text-xs font-bold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors"
                        >
                          Buy Package
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* ====================================================================
           CLASS-WISE BOOK ROWS & AVAILABLE UNASSIGNED SECTION
           ==================================================================== */}
      <section className="py-12 sm:py-16 max-w-7xl mx-auto px-4 sm:px-8 space-y-12">
        {fetchError && (
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 text-xs">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{fetchError}</span>
            </div>
            <button
              type="button"
              onClick={loadBooks}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-400 text-slate-950 font-bold text-[11px] hover:bg-amber-300"
            >
              <RefreshCw className="w-3 h-3" /> Retry
            </button>
          </div>
        )}

        {isLoading ? (
          <div className="space-y-8" aria-label="Loading books">
            {[0, 1].map((rowIdx) => (
              <div key={rowIdx} className="space-y-4">
                <div className="h-7 w-44 rounded-lg bg-slate-800/80 animate-pulse" />
                <div className="flex gap-5 overflow-hidden">
                  {[0, 1, 2].map((cardIdx) => (
                    <div
                      key={cardIdx}
                      className="w-[82vw] max-w-[320px] sm:w-[300px] shrink-0 h-[420px] rounded-3xl bg-slate-900/80 border border-slate-800 animate-pulse"
                    />
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : visibleClassRows.length === 0 && !showAvailableSection ? (
          <div className="rounded-3xl bg-[#0B1120] border border-slate-800 p-10 text-center space-y-3">
            <BookOpen className="w-10 h-10 text-slate-500 mx-auto" />
            <p className="text-sm font-bold text-white">No books match your current filters.</p>
            <p className="text-xs text-slate-400">Try clearing the search query or switching class/type filters.</p>
            <button
              type="button"
              onClick={() => {
                setSelectedClass('all');
                setSelectedType('all');
                setSearchQuery('');
              }}
              className="px-4 py-2 rounded-xl bg-amber-400 text-slate-950 text-xs font-bold hover:bg-amber-300"
            >
              Reset Filters
            </button>
          </div>
        ) : (
          <>
            {visibleClassRows.length > 0 && (
              <div className="space-y-12">
                {visibleClassRows.map((row) => {
                  const isRowHighlighted = highlightedClassSlug === row.slug;
                  const shareUrl =
                    typeof window !== 'undefined' ? buildClassShareUrl(window.location.origin, row.slug) : `/books?class=${row.slug}`;
                  const shareLinks = buildClassShareLinks(`${row.name} Books | Adept Eduverse`, shareUrl);

                  return (
                    <div
                      key={row.slug}
                      id={`class-row-${row.slug}`}
                      className={`space-y-4 rounded-3xl transition-all duration-500 ${
                        isRowHighlighted ? 'p-3 sm:p-4 ring-2 ring-amber-400 bg-amber-400/5' : ''
                      }`}
                    >
                      {/* Row Header: Share button, class name, book count on left; arrows on right */}
                      <div className="flex items-center justify-between gap-3">
                        <div className="flex items-center gap-2.5 min-w-0 relative">
                          <button
                            type="button"
                            onClick={() => handleClassShareClick(row.slug, row.name)}
                            aria-label={`Share ${row.name} books`}
                            aria-expanded={openShareClassSlug === row.slug}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-slate-200 hover:text-amber-400 border border-slate-800 hover:border-amber-400/50 text-xs font-semibold transition-colors shrink-0 cursor-pointer"
                          >
                            <Share2 className="w-3.5 h-3.5" />
                            <span>Share</span>
                          </button>
                          <h3 className="text-lg sm:text-xl font-extrabold text-white truncate">
                            {row.name}
                          </h3>
                          <span className="text-xs font-semibold text-slate-400 shrink-0">
                            ({row.books.length} {row.books.length === 1 ? 'book' : 'books'})
                          </span>

                      {openShareClassSlug === row.slug && (
                        <div
                          ref={sharePopoverRef}
                          role="dialog"
                          aria-label={`Share ${row.name} books`}
                          className="absolute left-0 top-11 z-50 w-64 rounded-2xl bg-slate-900 border border-slate-700 shadow-2xl p-2 space-y-1"
                        >
                          <button
                            type="button"
                            onClick={() => handleCopyClassLink(row.slug)}
                            aria-label={`Copy link for ${row.name} books`}
                            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-semibold text-slate-200 hover:bg-slate-800 text-left cursor-pointer"
                          >
                            {copiedClassSlug === row.slug ? (
                              <>
                                <Check className="w-4 h-4 text-emerald-400" />
                                <span className="text-emerald-300">Copied ✓</span>
                              </>
                            ) : (
                              <>
                                <Copy className="w-4 h-4 text-amber-400" />
                                <span>Copy link</span>
                              </>
                            )}
                          </button>
                          <a
                            href={shareLinks.whatsapp}
                            target="_blank"
                            rel="noopener noreferrer"
                            aria-label={`Share ${row.name} books on WhatsApp`}
                            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-semibold text-slate-200 hover:bg-slate-800"
                          >
                            <MessageCircle className="w-4 h-4 text-emerald-400" />
                            <span>WhatsApp</span>
                          </a>
                          <a
                            href={shareLinks.gmail}
                            target="_blank"
                            rel="noopener noreferrer"
                            aria-label={`Share ${row.name} books via Gmail`}
                            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-semibold text-slate-200 hover:bg-slate-800"
                          >
                            <Mail className="w-4 h-4 text-rose-400" />
                            <span>Gmail</span>
                          </a>
                          <a
                            href={shareLinks.email}
                            target="_blank"
                            rel="noopener noreferrer"
                            aria-label={`Share ${row.name} books via Email`}
                            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-semibold text-slate-200 hover:bg-slate-800"
                          >
                            <Mail className="w-4 h-4 text-sky-400" />
                            <span>Email</span>
                          </a>
                          <a
                            href={shareLinks.telegram}
                            target="_blank"
                            rel="noopener noreferrer"
                            aria-label={`Share ${row.name} books on Telegram`}
                            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-semibold text-slate-200 hover:bg-slate-800"
                          >
                            <Send className="w-4 h-4 text-sky-400" />
                            <span>Telegram</span>
                          </a>
                          <a
                            href={shareLinks.x}
                            target="_blank"
                            rel="noopener noreferrer"
                            aria-label={`Share ${row.name} books on X`}
                            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-semibold text-slate-200 hover:bg-slate-800"
                          >
                            <Share2 className="w-4 h-4 text-slate-300" />
                            <span>X (Twitter)</span>
                          </a>
                        </div>
                      )}
                    </div>

                    <div className="hidden sm:flex items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() =>
                          rowScrollRefs.current[row.slug]?.scrollBy({ left: -340, behavior: 'smooth' })
                        }
                        aria-label={`Scroll ${row.name} left`}
                        className="p-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-slate-300 border border-slate-800 cursor-pointer"
                      >
                        <ChevronLeft className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          rowScrollRefs.current[row.slug]?.scrollBy({ left: 340, behavior: 'smooth' })
                        }
                        aria-label={`Scroll ${row.name} right`}
                        className="p-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-slate-300 border border-slate-800 cursor-pointer"
                      >
                        <ChevronRight className="w-4 h-4" />
                      </button>
                    </div>
                  </div>

                  {/* Horizontal Scroll Row */}
                  <div
                    ref={(el) => {
                      rowScrollRefs.current[row.slug] = el;
                    }}
                    className="flex gap-5 overflow-x-auto snap-x snap-mandatory scroll-smooth pb-3"
                  >
                    {row.books.map((book) => {
                      const rawDigital = Number(book.digital_price ?? book.digitalPrice ?? 299);
                      const rawHardcopy = Number(book.hardcopy_price ?? book.hardcopyPrice ?? 399);
                      const rawOriginal = Number(book.original_price ?? book.originalPrice ?? (rawHardcopy + 100));
                      const discountPercent = Math.round(((rawOriginal - rawDigital) / rawOriginal) * 100);
                      const coverUrl = getBookCoverImage(book);
                      const bookSlug = book.slug || book.id || '';
                      const shortAlias = getBookShortAlias(book);
                      const isHighlighted = highlightedAlias === shortAlias || isBookMatch(book, highlightedAlias || '');

                      return (
                        <div
                          key={`${row.slug}-${bookSlug}`}
                          id={`book-${shortAlias}`}
                          data-slug={bookSlug}
                          data-alias={shortAlias}
                          className={`group relative w-[82vw] max-w-[320px] sm:w-[300px] shrink-0 snap-start rounded-3xl bg-[#0B1120] transition-all duration-500 flex flex-col min-w-0 overflow-hidden shadow-lg ${
                            isHighlighted
                              ? 'border-2 border-amber-400 ring-4 ring-amber-400/90 shadow-[0_0_50px_rgba(245,200,66,0.85)] scale-[1.02] z-20'
                              : 'border border-slate-800 hover:border-indigo-500/60 hover:shadow-2xl hover:shadow-indigo-950/40'
                          }`}
                        >
                {/* Anchor target for clean native scroll */}
                <div id={shortAlias} className="scroll-mt-28" />

                {/* Gold Highlight Banner for direct shared link */}
                {isHighlighted && (
                  <div className="py-2 px-3 bg-gradient-to-r from-amber-400 via-amber-300 to-amber-500 text-slate-950 text-[11px] font-black text-center tracking-wider uppercase shadow-md flex items-center justify-center gap-1.5 animate-pulse">
                    <Sparkles className="w-3.5 h-3.5 fill-slate-950 text-slate-950" />
                    <span>Shared Book Selection • Direct View (No Login Required)</span>
                  </div>
                )}

                <div>
                  {/* Book Cover Container - Vertical Realistic Book Display */}
                  <div className="relative pt-6 pb-4 px-4 bg-gradient-to-b from-slate-950 to-[#0B1120] flex items-center justify-center border-b border-slate-800/60 overflow-hidden">
                    {/* Discount Badge (top left) */}
                    <div className="absolute top-3 left-3 z-20 flex flex-col gap-1.5 items-start">
                      <span className="px-2.5 py-0.5 rounded-md text-[11px] font-black uppercase tracking-wider bg-emerald-500 text-slate-950 shadow-md">
                        ↓ {discountPercent}% OFF
                      </span>
                      {book.class_label && (
                        <span className="px-2 py-0.5 rounded-md text-[10px] font-bold uppercase tracking-wider bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                          {book.class_label}
                        </span>
                      )}
                    </div>

                    {/* Book Badge (top right) */}
                    {book.badge && (
                      <div className="absolute top-3 right-3 z-20 px-2.5 py-0.5 rounded-md text-[10px] font-extrabold uppercase tracking-wider bg-amber-400 text-slate-950 shadow-md">
                        {book.badge}
                      </div>
                    )}

                    {/* Quick Floating Share Button on Cover */}
                    <button
                      type="button"
                      onClick={(e) => handleShareBook(e, book)}
                      title="Share this book"
                      aria-label={`Share ${book.title}`}
                      className="absolute bottom-3 left-3 z-20 p-2 rounded-xl bg-slate-900/80 hover:bg-slate-800 text-slate-300 hover:text-amber-400 border border-slate-700/80 hover:border-amber-400/60 transition-all backdrop-blur-md shadow-md flex items-center gap-1 cursor-pointer"
                    >
                      {copiedSlug === shortAlias ? (
                        <>
                          <Check className="w-3.5 h-3.5 text-emerald-400" />
                          <span className="text-[10px] text-emerald-400 font-bold pr-1">Copied!</span>
                        </>
                      ) : (
                        <>
                          <Share2 className="w-3.5 h-3.5" />
                          <span className="text-[10px] font-semibold pr-1">Share</span>
                        </>
                      )}
                    </button>

                    {/* Authentic 3D Book Cover View with Link to Details */}
                    <Link
                      href={`/books/${book.slug || book.id}`}
                      className="relative aspect-[3/4] w-full max-w-[210px] rounded-xl overflow-hidden shadow-2xl transition-transform duration-500 group-hover:scale-105 group-hover:-translate-y-1 bg-slate-950 block"
                    >
                      <Image
                        src={coverUrl}
                        alt={book.title}
                        fill
                        className="object-cover object-top"
                        sizes="(max-width: 768px) 100vw, (max-width: 1200px) 50vw, 25vw"
                      />
                    </Link>
                  </div>

                  {/* Body Content */}
                  <div className="p-5 space-y-3 min-w-0">
                    {/* Title with Link */}
                    <Link href={`/books/${book.slug || book.id}`} className="block min-w-0">
                      <h3 className="text-base font-bold text-white group-hover:text-amber-300 transition-colors leading-snug break-words [overflow-wrap:anywhere]">
                        {book.title}
                      </h3>
                    </Link>

                    {/* Author Credit */}
                    <div className="text-xs text-slate-400 flex items-start gap-1 min-w-0">
                      <GraduationCap className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                      <span className="min-w-0 break-words">By Ankit Kumar Sir (IIT Kharagpur)</span>
                    </div>

                    {/* Highlights */}
                    {book.highlights && book.highlights.length > 0 && (
                      <ul className="space-y-1.5 pt-2 border-t border-slate-800/60 min-w-0">
                        {book.highlights.slice(0, 3).map((h, i) => (
                          <li key={i} className="flex items-start gap-1.5 text-[11px] text-slate-300 min-w-0">
                            <CheckCircle2 className="w-3 h-3 text-emerald-400 shrink-0 mt-0.5" />
                            <span className="min-w-0 break-words [overflow-wrap:anywhere]">{h}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>

                {/* Footer / Pricing & Actions */}
                <div className="p-5 pt-0 space-y-3 mt-auto min-w-0">
                  {/* Pricing Box (matching Testbook reference) */}
                  <div className="p-3 rounded-2xl bg-slate-950/80 border border-slate-800">
                    <div className="flex items-baseline justify-between">
                      <div className="flex items-baseline gap-2">
                        <span className="text-base font-black text-white">
                          ₹{rawDigital}
                        </span>
                        <span className="text-xs text-slate-500 line-through">
                          ₹{rawOriginal}
                        </span>
                      </div>
                      <span className="text-[10px] text-emerald-400 font-semibold">
                        Digital PDF
                      </span>
                    </div>
                    <div className="flex items-baseline justify-between mt-1 pt-1 border-t border-slate-800/60 text-xs">
                      <span className="text-slate-400">Printed Book:</span>
                      <span className="font-extrabold text-amber-300">
                        ₹{rawHardcopy} <span className="text-[10px] text-slate-500 font-normal">+18% GST</span>
                      </span>
                    </div>
                  </div>

                  {/* Dual Action Buttons + Details Link */}
                  <div className="grid grid-cols-2 gap-2">
                    {book.has_pdf !== false ? (
                      <button
                        type="button"
                        onClick={() => handleOpenModal(book, 'DIGITAL')}
                        className="py-2 px-2.5 rounded-xl font-bold text-xs bg-indigo-600/20 hover:bg-indigo-600/30 text-indigo-300 border border-indigo-500/30 transition-all flex items-center justify-center gap-1 cursor-pointer"
                      >
                        <Download className="w-3.5 h-3.5" /> Digital
                      </button>
                    ) : (
                      <span className="py-2 px-2.5 rounded-xl font-medium text-[11px] bg-slate-900 text-slate-500 border border-slate-800 flex items-center justify-center gap-1 cursor-not-allowed">
                        Printed Only
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => handleOpenModal(book, 'HARDCOPY')}
                      className="py-2 px-2.5 rounded-xl font-bold text-xs bg-amber-400 hover:bg-amber-300 text-slate-950 font-extrabold shadow-md transition-all flex items-center justify-center gap-1 cursor-pointer"
                    >
                      <Truck className="w-3.5 h-3.5" /> Hard Copy
                    </button>
                  </div>

                  {/* Dedicated Share Button */}
                  <button
                    type="button"
                    onClick={(e) => handleShareBook(e, book)}
                    className="w-full py-2 px-3 rounded-xl text-xs font-semibold text-slate-300 hover:text-amber-300 bg-slate-900/80 hover:bg-slate-800 border border-slate-800 hover:border-amber-400/50 transition-all flex items-center justify-center gap-1.5 cursor-pointer"
                  >
                    {copiedSlug === shortAlias ? (
                      <>
                        <Check className="w-3.5 h-3.5 text-emerald-400" />
                        <span className="text-emerald-300 font-bold">✓ Direct Link Copied!</span>
                      </>
                    ) : (
                      <>
                        <Share2 className="w-3.5 h-3.5 text-amber-400" />
                        <span>Share Book Link</span>
                      </>
                    )}
                  </button>

                  <Link
                    href={`/books/${book.slug || book.id}`}
                    className="block text-center text-[11px] font-semibold text-slate-400 hover:text-amber-400 transition-colors pt-0.5"
                  >
                    View Table of Contents &amp; Previews →
                  </Link>
                </div>
              </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
            )}

            {showAvailableSection && (
              <div className={`space-y-6 ${visibleClassRows.length > 0 ? 'border-t border-slate-800/80 pt-10' : 'pt-4'}`}>
                <div>
                  <h2 className="text-xl sm:text-2xl font-black text-white flex items-center gap-2">
                    <BookOpen className="w-6 h-6 text-amber-400" />
                    <span>Available Textbooks &amp; Question Banks</span>
                  </h2>
                  <p className="text-xs text-slate-400 mt-1">
                    Showing {availableBooks.length} {availableBooks.length === 1 ? 'title' : 'titles'} authored by Ankit Sir with verified solutions.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-6 sm:gap-7">
                  {availableBooks.map((book) => {
                    const rawDigital = Number(book.digital_price ?? book.digitalPrice ?? 299);
                    const rawHardcopy = Number(book.hardcopy_price ?? book.hardcopyPrice ?? 399);
                    const rawOriginal = Number(book.original_price ?? book.originalPrice ?? (rawHardcopy + 100));
                    const discountPercent = Math.round(((rawOriginal - rawDigital) / rawOriginal) * 100);
                    const coverUrl = getBookCoverImage(book);
                    const bookSlug = book.slug || book.id || '';
                    const shortAlias = getBookShortAlias(book);
                    const isHighlighted = highlightedAlias === shortAlias || isBookMatch(book, highlightedAlias || '');

                    return (
                      <div
                        key={`available-${bookSlug}`}
                        id={`book-${shortAlias}`}
                        data-slug={bookSlug}
                        data-alias={shortAlias}
                        className={`group relative rounded-3xl bg-[#0B1120] transition-all duration-500 flex flex-col min-w-0 overflow-hidden shadow-lg ${
                          isHighlighted
                            ? 'border-2 border-amber-400 ring-4 ring-amber-400/90 shadow-[0_0_50px_rgba(245,200,66,0.85)] scale-[1.02] z-20'
                            : 'border border-slate-800 hover:border-indigo-500/60 hover:shadow-2xl hover:shadow-indigo-950/40'
                        }`}
                      >
                        <div id={shortAlias} className="scroll-mt-28" />
                        {isHighlighted && (
                          <div className="py-2 px-3 bg-gradient-to-r from-amber-400 via-amber-300 to-amber-500 text-slate-950 text-[11px] font-black text-center tracking-wider uppercase shadow-md flex items-center justify-center gap-1.5 animate-pulse">
                            <Sparkles className="w-3.5 h-3.5 fill-slate-950 text-slate-950" />
                            <span>Shared Book Selection • Direct View (No Login Required)</span>
                          </div>
                        )}
                        <div>
                          <div className="relative pt-6 pb-4 px-4 bg-gradient-to-b from-slate-950 to-[#0B1120] flex items-center justify-center border-b border-slate-800/60 overflow-hidden">
                            <div className="absolute top-3 left-3 z-20 flex flex-col gap-1.5 items-start">
                              <span className="px-2.5 py-0.5 rounded-md text-[11px] font-black uppercase tracking-wider bg-emerald-500 text-slate-950 shadow-md">
                                ↓ {discountPercent}% OFF
                              </span>
                              {book.class_label && (
                                <span className="px-2 py-0.5 rounded-md text-[10px] font-bold uppercase tracking-wider bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                                  {book.class_label}
                                </span>
                              )}
                            </div>
                            {book.badge && (
                              <div className="absolute top-3 right-3 z-20 px-2.5 py-0.5 rounded-md text-[10px] font-extrabold uppercase tracking-wider bg-amber-400 text-slate-950 shadow-md">
                                {book.badge}
                              </div>
                            )}
                            <button
                              type="button"
                              onClick={(e) => handleShareBook(e, book)}
                              title="Share this book"
                              aria-label={`Share ${book.title}`}
                              className="absolute bottom-3 left-3 z-20 p-2 rounded-xl bg-slate-900/80 hover:bg-slate-800 text-slate-300 hover:text-amber-400 border border-slate-700/80 hover:border-amber-400/60 transition-all backdrop-blur-md shadow-md flex items-center gap-1 cursor-pointer"
                            >
                              {copiedSlug === shortAlias ? (
                                <>
                                  <Check className="w-3.5 h-3.5 text-emerald-400" />
                                  <span className="text-[10px] text-emerald-400 font-bold pr-1">Copied!</span>
                                </>
                              ) : (
                                <>
                                  <Share2 className="w-3.5 h-3.5" />
                                  <span className="text-[10px] font-semibold pr-1">Share</span>
                                </>
                              )}
                            </button>
                            <Link
                              href={`/books/${book.slug || book.id}`}
                              className="relative aspect-[3/4] w-full max-w-[210px] rounded-xl overflow-hidden shadow-2xl transition-transform duration-500 group-hover:scale-105 group-hover:-translate-y-1 bg-slate-950 block"
                            >
                              <Image
                                src={coverUrl}
                                alt={book.title}
                                fill
                                className="object-cover object-top"
                                sizes="(max-width: 768px) 100vw, (max-width: 1200px) 50vw, 25vw"
                              />
                            </Link>
                          </div>
                          <div className="p-5 space-y-3 min-w-0">
                            <Link href={`/books/${book.slug || book.id}`} className="block min-w-0">
                              <h3 className="text-base font-bold text-white group-hover:text-amber-300 transition-colors leading-snug break-words [overflow-wrap:anywhere]">
                                {book.title}
                              </h3>
                            </Link>
                            <div className="text-xs text-slate-400 flex items-start gap-1 min-w-0">
                              <GraduationCap className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                              <span className="min-w-0 break-words">By Ankit Kumar Sir (IIT Kharagpur)</span>
                            </div>
                            {book.highlights && book.highlights.length > 0 && (
                              <ul className="space-y-1.5 pt-2 border-t border-slate-800/60 min-w-0">
                                {book.highlights.slice(0, 3).map((h, i) => (
                                  <li key={i} className="flex items-start gap-1.5 text-[11px] text-slate-300 min-w-0">
                                    <CheckCircle2 className="w-3 h-3 text-emerald-400 shrink-0 mt-0.5" />
                                    <span className="min-w-0 break-words [overflow-wrap:anywhere]">{h}</span>
                                  </li>
                                ))}
                              </ul>
                            )}
                          </div>
                        </div>
                        <div className="p-5 pt-0 space-y-3 mt-auto min-w-0">
                          <div className="p-3 rounded-2xl bg-slate-950/80 border border-slate-800">
                            <div className="flex items-baseline justify-between">
                              <div className="flex items-baseline gap-2">
                                <span className="text-base font-black text-white">₹{rawDigital}</span>
                                <span className="text-xs text-slate-500 line-through">₹{rawOriginal}</span>
                              </div>
                              <span className="text-[10px] text-emerald-400 font-semibold">Digital PDF</span>
                            </div>
                            <div className="flex items-baseline justify-between mt-1 pt-1 border-t border-slate-800/60 text-xs">
                              <span className="text-slate-400">Printed Book:</span>
                              <span className="font-extrabold text-amber-300">
                                ₹{rawHardcopy} <span className="text-[10px] text-slate-500 font-normal">+18% GST</span>
                              </span>
                            </div>
                          </div>
                          <div className="grid grid-cols-2 gap-2">
                            {book.has_pdf !== false ? (
                              <button
                                type="button"
                                onClick={() => handleOpenModal(book, 'DIGITAL')}
                                className="py-2 px-2.5 rounded-xl font-bold text-xs bg-indigo-600/20 hover:bg-indigo-600/30 text-indigo-300 border border-indigo-500/30 transition-all flex items-center justify-center gap-1 cursor-pointer"
                              >
                                <Download className="w-3.5 h-3.5" /> Digital
                              </button>
                            ) : (
                              <span className="py-2 px-2.5 rounded-xl font-medium text-[11px] bg-slate-900 text-slate-500 border border-slate-800 flex items-center justify-center gap-1 cursor-not-allowed">
                                Printed Only
                              </span>
                            )}
                            <button
                              type="button"
                              onClick={() => handleOpenModal(book, 'HARDCOPY')}
                              className="py-2 px-2.5 rounded-xl font-bold text-xs bg-amber-400 hover:bg-amber-300 text-slate-950 font-extrabold shadow-md transition-all flex items-center justify-center gap-1 cursor-pointer"
                            >
                              <Truck className="w-3.5 h-3.5" /> Hard Copy
                            </button>
                          </div>
                          <button
                            type="button"
                            onClick={(e) => handleShareBook(e, book)}
                            className="w-full py-2 px-3 rounded-xl text-xs font-semibold text-slate-300 hover:text-amber-300 bg-slate-900/80 hover:bg-slate-800 border border-slate-800 hover:border-amber-400/50 transition-all flex items-center justify-center gap-1.5 cursor-pointer"
                          >
                            {copiedSlug === shortAlias ? (
                              <>
                                <Check className="w-3.5 h-3.5 text-emerald-400" />
                                <span className="text-emerald-300 font-bold">✓ Direct Link Copied!</span>
                              </>
                            ) : (
                              <>
                                <Share2 className="w-3.5 h-3.5 text-amber-400" />
                                <span>Share Book Link</span>
                              </>
                            )}
                          </button>
                          <Link
                            href={`/books/${book.slug || book.id}`}
                            className="block text-center text-[11px] font-semibold text-slate-400 hover:text-amber-400 transition-colors pt-0.5"
                          >
                            View Table of Contents &amp; Previews →
                          </Link>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </>
        )}
      </section>

      {/* ====================================================================
           TRUST & GUARANTEE SECTION
           ==================================================================== */}
      <section className="py-16 bg-slate-950 border-t border-slate-800/80">
        <div className="max-w-7xl mx-auto px-4 sm:px-8">
          <div className="text-center max-w-2xl mx-auto mb-10">
            <h2 className="text-2xl font-bold text-white">Why Study From Adept Eduverse Books?</h2>
            <p className="mt-1.5 text-xs text-slate-400">Engineered for absolute conceptual clarity and top examination ranks.</p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-6">
            <div className="p-6 rounded-2xl bg-[#0B1120] border border-slate-800 space-y-3">
              <div className="w-10 h-10 rounded-xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
                <Star className="w-5 h-5" />
              </div>
              <h3 className="text-sm font-bold text-white">IIT Kharagpur Pedagogy</h3>
              <p className="text-xs text-slate-400 leading-relaxed">
                Authored by Ankit Sir (B.Tech IIT KGP). Every question is structured with first-principles depth and official marking criteria.
              </p>
            </div>

            <div className="p-6 rounded-2xl bg-[#0B1120] border border-slate-800 space-y-3">
              <div className="w-10 h-10 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
                <Download className="w-5 h-5" />
              </div>
              <h3 className="text-sm font-bold text-white">Instant Safe Digital Delivery</h3>
              <p className="text-xs text-slate-400 leading-relaxed">
                Immediately after Razorpay payment verification, your personalized high-resolution PDF download link is active for 7 days.
              </p>
            </div>

            <div className="p-6 rounded-2xl bg-[#0B1120] border border-slate-800 space-y-3">
              <div className="w-10 h-10 rounded-xl bg-sky-500/10 border border-sky-500/20 flex items-center justify-center text-sky-400">
                <Truck className="w-5 h-5" />
              </div>
              <h3 className="text-sm font-bold text-white">Pan-India Courier Dispatch</h3>
              <p className="text-xs text-slate-400 leading-relaxed">
                Printed physical editions are packed with protective bubble wrap and dispatched with live SMS and email consignment tracking.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Guest Checkout Modal */}
      {activeModalBook && (
        <BookPurchaseModal
          book={activeModalBook}
          initialFormat={modalFormat}
          onClose={() => setActiveModalBook(null)}
        />
      )}
      {activeModalPackage && (
        <BookPurchaseModal
          book={{
            id: String(activeModalPackage.id),
            slug: activeModalPackage.slug,
            title: activeModalPackage.title,
            badge: `${activeModalPackage.book_count} Books Bundle`,
            digital_price: activeModalPackage.package_price,
            gst_percent: activeModalPackage.gst_percent,
          }}
          initialFormat="DIGITAL"
          isPackage
          packageBooks={(activeModalPackage.books || []).map((b) => ({
            slug: b.slug || String(b.id),
            title: b.title,
          }))}
          onClose={() => setActiveModalPackage(null)}
        />
      )}
    </div>
  );
}
