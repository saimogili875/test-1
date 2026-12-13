import assert from 'node:assert/strict';
import test from 'node:test';
// @ts-expect-error Node native test runner requires explicit .ts extension
import { getShowcaseCardGridClass } from './landing-showcase-grid.ts';

test('even count keeps all cards single-column on desktop', () => {
  assert.equal(getShowcaseCardGridClass(0, 2), '');
  assert.equal(getShowcaseCardGridClass(1, 2), '');
  assert.equal(getShowcaseCardGridClass(3, 4), '');
});

test('odd count stretches only the last card across full desktop row', () => {
  assert.equal(getShowcaseCardGridClass(0, 1), 'md:col-span-2');
  assert.equal(getShowcaseCardGridClass(0, 3), '');
  assert.equal(getShowcaseCardGridClass(1, 3), '');
  assert.equal(getShowcaseCardGridClass(2, 3), 'md:col-span-2');
});

test('mobile preview forces single-column without md:col-span-2', () => {
  assert.equal(getShowcaseCardGridClass(0, 1, true), '');
  assert.equal(getShowcaseCardGridClass(2, 3, true), '');
});
