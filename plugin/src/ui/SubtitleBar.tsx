// The subtitle bar: last finished lines plus who is speaking right now, in the
// language each participant chose. Rendered into a transparent floating window.
import * as React from 'react';
import { useEffect, useState } from 'react';
import { dominantDir } from '../lib/dir';
import { useT } from '../lib/i18n';
import { usePrefs } from '../lib/prefs';
import { runtime } from '../lib/runtime';
import { captionText, useStore } from '../lib/store';

const KEEP_MS = 10000; // a finished line stays this long
const PARTIAL_MS = 4000; // a live line with no update disappears after this

const FONT = { s: 16, m: 20, l: 26 };

function Line({ speaker, text, live }: { speaker: string; text: string; live?: boolean }) {
  // The speaker name is isolated with <bdi> so a bilingual name never reorders the
  // sentence; the LINE direction comes from the sentence's dominant script.
  return (
    <div dir={dominantDir(text)} style={{ margin: '2px 0', opacity: live ? 0.85 : 1, fontStyle: live ? 'italic' : 'normal' }}>
      <span style={{ color: '#ffd54f', fontWeight: 600, marginInlineEnd: 8 }}><bdi>{speaker}</bdi></span>
      <span>{text}</span>
    </div>
  );
}

export function SubtitleBar(): React.ReactElement | null {
  const t = useT();
  const prefs = usePrefs();
  const captions = useStore((s) => s.captions);
  const partials = useStore((s) => s.partials);
  const room = useStore((s) => s.room);
  const conn = useStore((s) => s.conn);
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const show = prefs.show === null ? runtime.admin.showSubtitlesByDefault : prefs.show;
  const capturing = !!room?.capturing;
  const notice = capturing && runtime.admin.showTranscriptionNotice;
  if (conn === 'ended' || (!show && !notice)) return null;

  const recent = captions.filter((c) => now - c.ts < KEEP_MS).slice(-2);
  const live = Object.values(partials).filter((p) => now - p.at < PARTIAL_MS).slice(-2);
  const lines = show ? recent.map((c) => ({ c, ...captionText(c, prefs.readLang) })) : [];

  return (
    <div
      style={{
        position: 'fixed', left: '50%', bottom: 96, transform: 'translateX(-50%)', zIndex: 900,
        width: 'min(860px, 90vw)', pointerEvents: 'none', textAlign: 'center',
      }}
    >
      {notice && (
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: '#fff',
          background: 'rgba(198,40,40,.85)', borderRadius: 12, padding: '2px 10px', marginBottom: 4 }}
        >
          <span style={{ width: 8, height: 8, borderRadius: 4, background: '#fff' }} />
          {t('transcribing')}
        </div>
      )}
      {show && (lines.length > 0 || live.length > 0) && (
        <div style={{ background: 'rgba(0,0,0,.72)', color: '#fff', borderRadius: 8, padding: '6px 14px',
          fontSize: FONT[prefs.size], lineHeight: 1.35, textAlign: 'start' }}
        >
          {lines.map(({ c, text }) => <Line key={String(c.id)} speaker={c.speaker} text={text} />)}
          {live.map((p) => {
            const foreign = prefs.readLang !== 'orig' && p.lang && p.lang !== prefs.readLang;
            return (
              <Line key={`p-${p.speakerId}`} speaker={p.speaker} live
                text={foreign ? t('speaking') : p.text}
              />
            );
          })}
        </div>
      )}
    </div>
  );
}
