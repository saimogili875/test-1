import type { BookItem } from '@/components/books/BookPurchaseModal';

export interface BookClassRow {
  slug: string;
  name: string;
  order: number;
  numericClass: number | null;
  books: BookItem[];
}

export type BookSortBy = 'featured' | 'price-low' | 'price-high' | 'discount';

const ROMAN_VALUES: Record<string, number> = {
  I: 1,
  V: 5,
  X: 10,
  L: 50,
  C: 100,
  D: 500,
  M: 1000,
};
const CANONICAL_ROMAN_RE = /^(?=[MDCLXVI])M*(C[MD]|D?C{0,3})(X[CL]|L?X{0,3})(I[XV]|V?I{0,3})$/;
const CLASS_PREFIX_RE = /\b(?:class|std\.?)\s+([ivxlcdm]+|\d+)(?:st|nd|rd|th)?\b/i;
const DISALLOWED_NUM_PREFIX_RE = /\b(?:part|vol\.?|volume|phase|paper|set|edition|plan|section|level|book)\s+$/i;
const ARABIC_RE = /\b(\d+)(?:st|nd|rd|th)?\b/gi;
const ROMAN_TOKEN_RE = /\b([IVXLCDM]+)\b/g;

export function romanToInt(token?: string | null): number | null {
  const upper = (token || '').trim().toUpperCase();
  if (!upper || !CANONICAL_ROMAN_RE.test(upper)) return null;
  let total = 0;
  let prev = 0;
  for (let i = upper.length - 1; i >= 0; i -= 1) {
    const val = ROMAN_VALUES[upper[i]];
    if (val < prev) total -= val;
    else {
      total += val;
      prev = val;
    }
  }
  return total > 0 ? total : null;
}

export function extractClassNumber(name?: string | null, slug?: string | null): number | null {
  for (const raw of [name, slug]) {
    if (!raw) continue;
    const normalized = raw.replace(/-/g, ' ');
    const prefixMatch = normalized.match(CLASS_PREFIX_RE);
    if (prefixMatch) {
      const val = prefixMatch[1];
      if (/^\d+$/.test(val)) {
        const n = parseInt(val, 10);
        if (Number.isFinite(n) && n > 0) return n;
      } else {
        const r = romanToInt(val);
        if (r !== null) return r;
      }
    }
    for (const arabicMatch of normalized.matchAll(ARABIC_RE)) {
      const rawNum = arabicMatch[1];
      if (rawNum.length >= 4) continue;
      const before = normalized.slice(0, arabicMatch.index ?? 0);
      if (DISALLOWED_NUM_PREFIX_RE.test(before)) continue;
      const n = parseInt(rawNum, 10);
      if (Number.isFinite(n) && n > 0) return n;
    }
    for (const romanMatch of normalized.matchAll(ROMAN_TOKEN_RE)) {
      const tok = romanMatch[1];
      if (tok === 'I') continue;
      const before = normalized.slice(0, romanMatch.index ?? 0);
      if (DISALLOWED_NUM_PREFIX_RE.test(before)) continue;
      const r = romanToInt(tok);
      if (r !== null) return r;
    }
  }
  return null;
}

function sortBooksInList(books: BookItem[], sortBy: BookSortBy): BookItem[] {
  return [...books].sort((a, b) => {
    const priceA = Number(a.digital_price ?? a.digitalPrice ?? 299);
    const priceB = Number(b.digital_price ?? b.digitalPrice ?? 299);
    const origA = Number(a.original_price ?? a.originalPrice ?? 499);
    const origB = Number(b.original_price ?? b.originalPrice ?? 499);
    const discA = origA - priceA;
    const discB = origB - priceB;

    if (sortBy === 'price-low') return priceA - priceB;
    if (sortBy === 'price-high') return priceB - priceA;
    if (sortBy === 'discount') return discB - discA;

    const orderDiff = Number(a.display_order ?? 0) - Number(b.display_order ?? 0);
    if (orderDiff !== 0) return orderDiff;

    const timeA = a.created_at ? Date.parse(a.created_at) : 0;
    const timeB = b.created_at ? Date.parse(b.created_at) : 0;
    return timeA - timeB;
  });
}

export function splitBooksIntoRowsAndAvailable(
  books: BookItem[],
  sortBy: BookSortBy = 'featured'
): { classRows: BookClassRow[]; availableBooks: BookItem[] } {
  const rowMap = new Map<string, BookClassRow>();
  const seenPerRow = new Map<string, Set<string>>();
  const availableSeen = new Set<string>();
  const availableRaw: BookItem[] = [];

  for (const book of books) {
    const bookKey = String(book.slug || book.id || book.title);
    const classes = Array.isArray(book.academic_classes)
      ? book.academic_classes.filter((c) => c && c.slug)
      : [];

    if (classes.length === 0) {
      const derivedNum = extractClassNumber(book.title, book.class_label);
      if (derivedNum !== null) {
        const existingByNum = Array.from(rowMap.values()).find((r) => r.numericClass === derivedNum);
        const slug = existingByNum ? existingByNum.slug : `class-${derivedNum}`;
        const name = existingByNum ? existingByNum.name : `Class ${derivedNum}`;
        let row = rowMap.get(slug);
        if (!row) {
          row = {
            slug,
            name,
            order: derivedNum,
            numericClass: derivedNum,
            books: [],
          };
          rowMap.set(slug, row);
          seenPerRow.set(slug, new Set());
        }
        const seen = seenPerRow.get(slug)!;
        if (!seen.has(bookKey)) {
          seen.add(bookKey);
          row.books.push(book);
        }
        continue;
      }
      if (!availableSeen.has(bookKey)) {
        availableSeen.add(bookKey);
        availableRaw.push(book);
      }
      continue;
    }

    for (const cls of classes) {
      let row = rowMap.get(cls.slug);
      if (!row) {
        row = {
          slug: cls.slug,
          name: cls.name,
          order: typeof cls.order === 'number' ? cls.order : 0,
          numericClass: extractClassNumber(cls.name, cls.slug),
          books: [],
        };
        rowMap.set(cls.slug, row);
        seenPerRow.set(cls.slug, new Set());
      }
      const seen = seenPerRow.get(cls.slug)!;
      if (!seen.has(bookKey)) {
        seen.add(bookKey);
        row.books.push(book);
      }
    }
  }

  const classRows = Array.from(rowMap.values())
    .filter((row) => row.books.length > 0)
    .sort((a, b) => {
      if (a.numericClass !== null && b.numericClass !== null) {
        if (b.numericClass !== a.numericClass) return b.numericClass - a.numericClass;
      } else if (a.numericClass !== null) {
        return -1;
      } else if (b.numericClass !== null) {
        return 1;
      }
      if (a.order !== b.order) return a.order - b.order;
      return a.name.localeCompare(b.name);
    })
    .map((row) => ({
      ...row,
      books: sortBooksInList(row.books, sortBy),
    }));

  return {
    classRows,
    availableBooks: sortBooksInList(availableRaw, sortBy),
  };
}

export function buildClassShareUrl(origin: string, classSlug: string): string {
  const cleanOrigin = origin.replace(/\/+$/, '');
  return `${cleanOrigin}/books?class=${encodeURIComponent(classSlug)}`;
}

export function buildClassShareLinks(title: string, shareUrl: string) {
  return {
    whatsapp: `https://wa.me/?text=${encodeURIComponent(`${title} ${shareUrl}`)}`,
    gmail: `https://mail.google.com/mail/?view=cm&su=${encodeURIComponent(title)}&body=${encodeURIComponent(shareUrl)}`,
    email: `mailto:?subject=${encodeURIComponent(title)}&body=${encodeURIComponent(shareUrl)}`,
    telegram: `https://t.me/share/url?url=${encodeURIComponent(shareUrl)}&text=${encodeURIComponent(title)}`,
    x: `https://twitter.com/intent/tweet?text=${encodeURIComponent(title)}&url=${encodeURIComponent(shareUrl)}`,
  };
}

export function resolveTargetClassSlug(
  rows: BookClassRow[],
  rawClassParam: string | null | undefined
): string | null {
  const clean = (rawClassParam || '').trim();
  if (!clean) return null;
  const matched = rows.find((r) => r.slug === clean);
  return matched ? matched.slug : null;
}
