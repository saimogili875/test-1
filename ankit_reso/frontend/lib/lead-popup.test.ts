import assert from 'node:assert/strict';
import test from 'node:test';
// @ts-expect-error Node native test runner requires explicit .ts extension
import { isExcludedLeadPath, shouldShowLeadPopup } from './lead-popup.ts';

test('isExcludedLeadPath blocks admin, auth, checkout, payment, and order pages', () => {
  assert.equal(isExcludedLeadPath('/admin'), true);
  assert.equal(isExcludedLeadPath('/admin/leads'), true);
  assert.equal(isExcludedLeadPath('/sign-in'), true);
  assert.equal(isExcludedLeadPath('/sign-in/factor-one'), true);
  assert.equal(isExcludedLeadPath('/books/order/abc-123'), true);
  assert.equal(isExcludedLeadPath('/checkout'), true);
  assert.equal(isExcludedLeadPath('/payment/verify'), true);
  assert.equal(isExcludedLeadPath('/'), false);
  assert.equal(isExcludedLeadPath('/books'), false);
  assert.equal(isExcludedLeadPath('/courses'), false);
});

test('shouldShowLeadPopup enforces auth, enabled, submitted, snooze, and excluded path rules', () => {
  const base = {
    isAuthenticated: false,
    isAuthLoading: false,
    isEnabled: true,
    pathname: '/books',
    nowMs: 1_000_000,
    snoozedUntilMs: null,
    submittedFlag: false,
  };

  assert.equal(shouldShowLeadPopup(base), true);
  assert.equal(shouldShowLeadPopup({ ...base, isAuthenticated: true }), false);
  assert.equal(shouldShowLeadPopup({ ...base, isAuthLoading: true }), false);
  assert.equal(shouldShowLeadPopup({ ...base, isEnabled: false }), false);
  assert.equal(shouldShowLeadPopup({ ...base, submittedFlag: true }), false);
  assert.equal(shouldShowLeadPopup({ ...base, pathname: '/admin/students' }), false);
  assert.equal(shouldShowLeadPopup({ ...base, snoozedUntilMs: 1_000_500 }), false);
  assert.equal(shouldShowLeadPopup({ ...base, snoozedUntilMs: 999_999 }), true);
});
