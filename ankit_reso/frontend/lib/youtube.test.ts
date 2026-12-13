import test from 'node:test';
import assert from 'node:assert/strict';
// @ts-expect-error Node native TS test import
import { extractYoutubeId } from './youtube.ts';

const id = 'dQw4w9WgXcQ';
const ok = [
  `https://www.youtube.com/watch?v=${id}`,
  `https://www.youtube.com/watch?feature=share&v=${id}&t=10s`,
  `https://m.youtube.com/watch?v=${id}`,
  `https://youtu.be/${id}?si=abc`,
  `https://www.youtube.com/live/${id}?si=x`,
  `https://www.youtube.com/embed/${id}`,
  `https://www.youtube-nocookie.com/embed/${id}`,
  `https://www.youtube.com/shorts/${id}`,
  `https://studio.youtube.com/video/${id}/edit`,
  `www.youtube.com/watch?v=${id}`,
  `  ${id}  `,
];
for (const u of ok) test(`accepts ${u}`, () => assert.equal(extractYoutubeId(u), id));

for (const u of ['', 'hello', 'https://www.youtube.com/playlist?list=PLabc', 'https://example.com/watch?v=short']) {
  test(`rejects "${u}"`, () => assert.equal(extractYoutubeId(u), null));
}
