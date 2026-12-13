import test from 'node:test';
import assert from 'node:assert/strict';
import {
  getSafeLectureNumber,
  validateLectureSubmission,
  // @ts-expect-error Node native TS test import
} from './lecture-form-helpers.ts';

test('getSafeLectureNumber falls back to lecturesList.length + 1 for empty, 0, or NaN', () => {
  assert.equal(getSafeLectureNumber('', 31), 32);
  assert.equal(getSafeLectureNumber(0, 31), 32);
  assert.equal(getSafeLectureNumber(Number.NaN, 31), 32);
  assert.equal(getSafeLectureNumber(-2, 10), 11);
  assert.equal(getSafeLectureNumber(5, 31), 5);
});

test('validateLectureSubmission returns explicit modal errors for missing location, title, or invalid YouTube URL', () => {
  const missingLoc = validateLectureSubmission({
    hasCourse: true,
    hasLocation: false,
    title: 'Limits',
    videoMode: 'YOUTUBE',
    youtubeUrl: '',
  });
  assert.ok(missingLoc.error?.includes('Change'));

  const missingTitle = validateLectureSubmission({
    hasCourse: true,
    hasLocation: true,
    title: '   ',
    videoMode: 'YOUTUBE',
    youtubeUrl: '',
  });
  assert.equal(missingTitle.error, 'Lecture title is required.');

  const badYt = validateLectureSubmission({
    hasCourse: true,
    hasLocation: true,
    title: 'Limits',
    videoMode: 'YOUTUBE',
    youtubeUrl: 'https://example.com/not-youtube',
  });
  assert.equal(badYt.error, 'Invalid YouTube URL or 11-character video ID.');

  const goodYt = validateLectureSubmission({
    hasCourse: true,
    hasLocation: true,
    title: 'Limits',
    videoMode: 'YOUTUBE',
    youtubeUrl: 'https://youtu.be/dQw4w9WgXcQ',
  });
  assert.equal(goodYt.error, null);
  assert.equal(goodYt.youtubeId, 'dQw4w9WgXcQ');
});
