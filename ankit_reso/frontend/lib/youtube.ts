const ID = '([A-Za-z0-9_-]{11})';

export function extractYoutubeId(input: string): string | null {
  const trimmed = (input || '').trim().slice(0, 500);
  if (!trimmed) return null;
  if (new RegExp(`^${ID}$`).test(trimmed)) return trimmed;

  const candidate = /^[a-z][a-z0-9+.-]*:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
  try {
    const url = new URL(candidate);
    const host = url.hostname.toLowerCase().replace(/^(www|m|music)\./, '');
    const isYoutube = host === 'youtube.com' || host === 'youtube-nocookie.com' || host === 'studio.youtube.com';
    if (host === 'youtu.be') {
      const m = url.pathname.match(new RegExp(`^/${ID}(?:/|$)`));
      return m ? m[1] : null;
    }
    if (isYoutube) {
      const v = url.searchParams.get('v');
      if (v && new RegExp(`^${ID}$`).test(v)) return v;
      const m = url.pathname.match(new RegExp(`^/(?:embed|shorts|live|v|video)/${ID}(?:/|$)`));
      if (m) return m[1];
    }
  } catch {
    // fall through to the loose pattern below
  }
  const loose = trimmed.match(new RegExp(`(?:v=|youtu\\.be/|embed/|shorts/|live/)${ID}`));
  return loose ? loose[1] : null;
}
