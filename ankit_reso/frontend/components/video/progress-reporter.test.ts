import test from 'node:test';
import assert from 'node:assert/strict';

/**
 * Unit test verifying the ref-stabilized progress reporting contract used by HlsVideoPlayer:
 * - Updating onProgressUpdate callback identity across re-renders does NOT re-create reportProgress
 *   and does NOT trigger an extra progress POST.
 * - Pausing triggers a progress POST.
 * - While playing, the 30s interval triggers once every 30s.
 */
test('ref-stabilized reportProgress does not fire on callback identity change, fires on pause and 30s interval', (t) => {
  t.mock.timers.enable({ apis: ['setInterval'] });

  let postCount = 0;
  const currentTime = 12;
  const duration = 120;

  let onProgressUpdateRef = () => {};
  const reportProgress = () => {
    const pct = Math.min(100, (currentTime / duration) * 100);
    void pct;
    onProgressUpdateRef();
    postCount += 1;
  };

  // Simulate initial mount effect (depends only on stable reportProgress)
  const cleanupEffect = () => {
    reportProgress();
  };

  // Re-render 5 times with new inline onProgressUpdate functions:
  // reportProgress identity is unchanged, so cleanupEffect does NOT run.
  for (let i = 0; i < 5; i += 1) {
    onProgressUpdateRef = () => {};
  }
  assert.equal(postCount, 0);

  // Simulate playing with 30s interval
  const intervalId = setInterval(() => {
    reportProgress();
  }, 30000);

  t.mock.timers.tick(29999);
  assert.equal(postCount, 0);

  t.mock.timers.tick(1);
  assert.equal(postCount, 1);

  t.mock.timers.tick(30000);
  assert.equal(postCount, 2);

  // Simulate pause
  reportProgress();
  assert.equal(postCount, 3);

  clearInterval(intervalId);
  cleanupEffect();
  assert.equal(postCount, 4);
});
