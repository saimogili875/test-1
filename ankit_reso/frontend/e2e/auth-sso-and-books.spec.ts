import { test, expect } from '@playwright/test';
import { isClerkSignInPath } from '../lib/auth-tab';
import { getBookCoverImage, getLocalBookCoverFallback } from '../lib/book-covers';

test.describe('Bug 1: Google & Social Sign-In Tab Routing', () => {
  test('isClerkSignInPath helper matches sub-paths accurately', () => {
    expect(isClerkSignInPath('/sign-in')).toBe(false);
    expect(isClerkSignInPath('/sign-in/')).toBe(false);
    expect(isClerkSignInPath('/sign-in/sso-callback')).toBe(true);
    expect(isClerkSignInPath('/sign-in/factor-one')).toBe(true);
  });

  test('/sign-in defaults to Student ID & Password tab', async ({ page }) => {
    await page.goto('/sign-in');
    await expect(page.getByText('Student ID / Email / Phone')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sign In to Dashboard' })).toBeVisible();
  });

  test('/sign-in/sso-callback renders Google & Social tab on first load and after reload', async ({ page }) => {
    await page.goto('/sign-in/sso-callback');
    await expect(page.getByRole('button', { name: 'Sign In to Dashboard' })).toHaveCount(0);

    const googleTab = page.getByRole('button', { name: 'Google & Social' });
    await expect(googleTab).toHaveClass(/bg-white/);

    await page.reload();
    await expect(page.getByRole('button', { name: 'Sign In to Dashboard' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Google & Social' })).toHaveClass(/bg-white/);
  });
});

test.describe('Bug 2: Book Cover Images on /courses and /books', () => {
  test('shared getBookCoverImage resolves remote URLs and local fallbacks consistently', () => {
    const r2Url = 'https://pub-961801f7adad4935b0df5a9341dfbcc0.r2.dev/images/books/sample.webp';
    expect(getBookCoverImage({ title: 'Test Book', cover_image: r2Url })).toBe(r2Url);
    expect(getBookCoverImage({ slug: 'cbse-10-advanced-question-bank', title: 'Adv', cover_image: '' })).toBe(
      '/images/books/cbse-10-advanced-question-bank.jpg'
    );
    expect(getLocalBookCoverFallback({ slug: 'cbse-10-pyq-mathematics', title: 'PYQ' })).toBe(
      '/images/books/cbse-10-pyq-mathematics.jpg'
    );
  });

  test('/courses renders cover images, handles missing cover, and falls back on broken remote URL', async ({ page }) => {
    await page.route('**/api/books**', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          {
            id: 'book-1',
            slug: 'cbse-10-pyq-mathematics',
            title: 'PYQ Mathematics Class X',
            subtitle: 'Past 10 Years',
            badge: 'Official PYQ',
            digital_price: '299.00',
            hardcopy_price: '399.00',
            cover_image: '/images/books/cbse-10-pyq-mathematics.jpg',
            highlights: ['10+ Years solved'],
          },
          {
            id: 'book-2',
            slug: 'cbse-10-advanced-question-bank',
            title: 'Advanced Question Bank Class X',
            subtitle: 'Missing cover_image in DB',
            badge: 'JEE Foundation',
            digital_price: '299.00',
            hardcopy_price: '399.00',
            cover_image: '',
            highlights: ['1,500+ problems'],
          },
          {
            id: 'book-3',
            slug: 'cbse-10-mental-ability-reasoning',
            title: 'Mental Ability Broken Cover Test',
            subtitle: 'Simulates broken remote cover',
            badge: 'Reasoning',
            digital_price: '299.00',
            hardcopy_price: '399.00',
            cover_image: 'https://adepteduverse.com/non-existent-broken-cover.webp',
            highlights: ['Logical tricks'],
          },
        ]),
      });
    });

    await page.goto('/courses');
    await expect(page.getByRole('img', { name: 'PYQ Mathematics Class X' })).toBeVisible();
    await expect(page.getByRole('img', { name: 'Advanced Question Bank Class X' })).toBeVisible();
    const brokenImg = page.getByRole('img', { name: 'Mental Ability Broken Cover Test' });
    await brokenImg.scrollIntoViewIfNeeded();
    await expect(brokenImg).toBeVisible();
    // After broken remote URL fails, onError swaps to local /images/books/cbse-10-mental-ability-reasoning.jpg
    await expect(brokenImg).toHaveAttribute('src', /cbse-10-mental-ability-reasoning\.jpg/);
  });
});
