export interface BookCoverInput {
  slug?: string;
  title?: string;
  cover_image?: string;
}

/**
 * Resolves the local static fallback cover path under /images/books/ based on
 * the book's slug or title. Used both when cover_image is empty and as an onError fallback.
 */
export function getLocalBookCoverFallback(book?: BookCoverInput | null): string {
  if (!book) return '/images/books/cbse-10-pyq-mathematics.jpg';
  const slug = (book.slug || '').toLowerCase();
  const title = (book.title || '').toLowerCase();

  // 1. Advanced Question Bank (Check first so "complete syllabus" in title doesn't override)
  if (
    slug.includes('advanced') ||
    slug.includes('question-bank') ||
    slug.includes('adv-qb') ||
    slug.includes('adv-prob') ||
    title.includes('advanced') ||
    title.includes('question bank') ||
    title.includes('problem book')
  ) {
    return '/images/books/cbse-10-advanced-question-bank.jpg';
  }

  // 2. Official PYQ (Previous Years Questions)
  if (
    slug.includes('pyq') ||
    title.includes('previous years') ||
    title.includes('pyq') ||
    title.includes('solved')
  ) {
    return '/images/books/cbse-10-pyq-mathematics.jpg';
  }

  // 3. Mental Ability & Logical Reasoning
  if (
    slug.includes('mental-ability') ||
    title.includes('mental ability') ||
    title.includes('reasoning') ||
    title.includes('logical')
  ) {
    return '/images/books/cbse-10-mental-ability-reasoning.jpg';
  }

  // 4. Mathematics Complete Syllabus (Textbook)
  if (
    slug.includes('complete') ||
    title.includes('complete syllabus') ||
    title.includes('best school book') ||
    title.includes('textbook')
  ) {
    return '/images/books/cbse-10-mathematics-complete.jpg';
  }

  return '/images/books/cbse-10-pyq-mathematics.jpg';
}

/**
 * Shared cover image resolver used by both /books and /courses (BookCatalogSection).
 */
export function getBookCoverImage(book?: BookCoverInput | null): string {
  if (!book) return '/images/books/cbse-10-pyq-mathematics.jpg';
  const rawCover = (book.cover_image || '').trim();

  if (
    rawCover &&
    (rawCover.startsWith('https://') || rawCover.startsWith('/')) &&
    !rawCover.includes('/images/ankit')
  ) {
    return rawCover;
  }

  return getLocalBookCoverFallback(book);
}
