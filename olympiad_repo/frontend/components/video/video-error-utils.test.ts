import test from 'node:test';
import assert from 'node:assert/strict';
import {
  classifyHlsError,
  classifyNativeVideoError,
  createBoundedRetryScheduler,
  extractSafeUrlParts,
// @ts-expect-error Node 24 native TS test import
} from './video-error-utils.ts';

test('MediaError codes 3 and 4 map to unsupported format message', () => {
  for (const code of [3, 4]) {
    const res = classifyNativeVideoError(code, 'https://r2.example.com/originals/lec.mp4?X-Amz-Signature=secret');
    assert.match(res.message, /format is not supported by your browser/i);
    assert.equal(res.details.kind, 'native');
    assert.equal(res.details.code, code);
  }
});

test('MediaError codes 1 and 2 map to connection message', () => {
  for (const code of [1, 2]) {
    const res = classifyNativeVideoError(code, 'https://r2.example.com/originals/lec.mp4?token=abc');
    assert.match(res.message, /Could not reach the video server/i);
  }
});

test('403 and 404 HTTP status map to exact denied/not-found messages', () => {
  const err403 = classifyHlsError('networkError', 'manifestLoadError', 403, 'https://video.adepteduverse.com/123_u_sig/videos/v1/master.m3u8?q=1');
  assert.match(err403.message, /Access to this video was denied \(403\)/i);
  assert.equal(err403.details.httpStatus, 403);

  const err404 = classifyHlsError('networkError', 'fragLoadError', 404, 'https://video.adepteduverse.com/123_u_sig/videos/v1/seg.ts');
  assert.match(err404.message, /The video file was not found \(404\)/i);
  assert.equal(err404.details.httpStatus, 404);
});

test('startLoad retries stop after 3 attempts with 1s, 2s, 4s backoff', () => {
  const scheduler = createBoundedRetryScheduler();
  assert.equal(scheduler.nextDelayMs(), 1000);
  assert.equal(scheduler.nextDelayMs(), 2000);
  assert.equal(scheduler.nextDelayMs(), 4000);
  assert.equal(scheduler.nextDelayMs(), null);
  assert.equal(scheduler.attempts, 3);
});

test('extractSafeUrlParts and classified details never leak query strings or tokens', () => {
  const secretToken = '1799999999_user123_deadbeefcafebabe';
  const raw = `https://video.adepteduverse.com/${secretToken}/videos/vid-1/master.m3u8?X-Amz-Signature=supersecret`;
  const parts = extractSafeUrlParts(raw);
  assert.equal(parts.urlHost, 'video.adepteduverse.com');
  assert.equal(parts.urlExt, '.m3u8');

  const classified = classifyHlsError('networkError', 'manifestLoadError', 403, raw);
  const serialized = JSON.stringify(classified);
  assert.equal(serialized.includes(secretToken), false);
  assert.equal(serialized.includes('supersecret'), false);
  assert.equal(serialized.includes('X-Amz-Signature'), false);
});
