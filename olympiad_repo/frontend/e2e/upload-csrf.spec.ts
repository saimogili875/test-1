import { test, expect } from '@playwright/test';
import { isCsrfErrorResponse } from '../lib/upload-headers';

test.describe('Part 1: Upload CSRF Headers & Auto-Recovery', () => {
  test('isCsrfErrorResponse detects 403 CSRF failures only', () => {
    expect(isCsrfErrorResponse(403, { detail: 'CSRF Failed: CSRF token missing.' })).toBe(true);
    expect(isCsrfErrorResponse(403, 'CSRF token missing or incorrect.')).toBe(true);
    expect(isCsrfErrorResponse(403, { detail: 'You do not have permission to perform this action.' })).toBe(false);
    expect(isCsrfErrorResponse(400, { detail: 'CSRF error' })).toBe(false);
    expect(isCsrfErrorResponse(200, { detail: 'CSRF ok' })).toBe(false);
  });

  test('Course Cover Image upload sends X-CSRFToken and auto-recovers once from 403 CSRF', async ({ page, context }) => {
    await context.addCookies([
      { name: 'user_role', value: 'ADMIN', url: 'http://localhost:3008' },
      { name: 'auth_session', value: 'admin-mock-session', url: 'http://localhost:3008' },
      { name: 'sessionid', value: 'admin-django-session', url: 'http://localhost:3008' },
      { name: 'csrftoken', value: 'stale-csrf-token', url: 'http://localhost:3008' },
    ]);

    let csrfRefreshCalls = 0;
    const seenUploadCsrfHeaders: Array<string | undefined> = [];

    await page.route(/\/api\//, async (route) => {
      const url = route.request().url();
      const method = route.request().method();

      if (url.includes('/api/auth/me')) {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            authenticated: true,
            user: {
              id: 'admin-uuid-1',
              username: 'admin',
              full_name: 'Lead Admin',
              email: 'admin@example.com',
              role: 'ADMIN',
              is_admin: true,
              is_staff: true,
            },
          }),
        });
        return;
      }

      if (url.includes('/api/auth/csrf')) {
        csrfRefreshCalls += 1;
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          headers: {
            'Set-Cookie': 'csrftoken=fresh-csrf-token; Path=/',
          },
          body: JSON.stringify({ csrfToken: 'fresh-csrf-token' }),
        });
        return;
      }

      if (url.includes('/api/admin-panel/courses/upload-image')) {
        const headers = route.request().headers();
        const csrfHeader = headers['x-csrftoken'] || headers['x-csrf-token'];
        seenUploadCsrfHeaders.push(csrfHeader);

        if (seenUploadCsrfHeaders.length === 1) {
          await route.fulfill({
            status: 403,
            contentType: 'application/json',
            body: JSON.stringify({ detail: 'CSRF Failed: CSRF token missing.' }),
          });
          return;
        }

        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            image_url: 'https://pub-r2.test/images/courses/recovered.webp',
            image_key: 'images/courses/recovered.webp',
          }),
        });
        return;
      }

      if (url.includes('/api/admin-panel/classes')) {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify([{ id: 'cls-10', name: 'Class 10', code: 'class10' }]),
        });
        return;
      }

      if (url.includes('/api/admin-panel/courses') && method === 'GET' && !url.includes('/upload-image')) {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify([
            {
              id: 'course-1',
              title: 'CSRF Test Course',
              slug: 'csrf-test-course',
              is_published: true,
              price: 0,
              allow_self_enrollment: true,
              classes: ['cls-10'],
              subjects: [],
            },
          ]),
        });
        return;
      }

      if (method === 'GET') {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ results: [], count: 0 }),
        });
        return;
      }

      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ ok: true }),
      });
    });

    await page.goto('/admin/courses');

    const courseCard = page.getByText('CSRF Test Course').first();
    await courseCard.click();

    const fileInput = page.locator('input[type="file"]').first();
    await fileInput.setInputFiles({
      name: 'cover.png',
      mimeType: 'image/png',
      buffer: Buffer.from(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
        'base64'
      ),
    });

    await expect.poll(() => seenUploadCsrfHeaders.length, { timeout: 10000 }).toBe(2);
    expect(seenUploadCsrfHeaders[0]).toBe('stale-csrf-token');
    expect(seenUploadCsrfHeaders[1]).toBe('fresh-csrf-token');
    expect(csrfRefreshCalls).toBeGreaterThanOrEqual(1);
    await expect(page.getByText(/CSRF Failed/i)).toHaveCount(0);
  });
});
