// The whole meeting so far: who said what, with downloads.
import * as React from 'react';
import { useEffect, useMemo, useState } from 'react';
import { dominantDir } from '../lib/dir';
import { useT } from '../lib/i18n';
import { usePrefs } from '../lib/prefs';
import { runtime } from '../lib/runtime';
import { captionText, useStore } from '../lib/store';
import { Caption } from '../lib/types';
import * as st from './styles';

interface Item { id: number; ts: number; userId: string; speaker: string; lang: string; text: string; tr: Record<string, string> }

export function TranscriptTab(): React.ReactElement {
  const t = useT();
  const prefs = usePrefs();
  const live = useStore((s) => s.captions);
  const conn = useStore((s) => s.conn);
  const [history, setHistory] = useState<Caption[]>([]);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!runtime.client || conn !== 'open') return;
    runtime.client.api<{ items: Item[] }>('GET', '/api/transcript')
      .then((r) => setHistory(r.items.map((i) => ({ ...i, speakerId: i.userId, ts: i.ts * 1000 }))))
      .catch((e) => setError((e as Error).message));
  }, [conn]);

  // stored history + anything that arrived live since (never the test lines)
  const all = useMemo(() => {
    const seen = new Set(history.map((h) => h.id));
    return history.concat(live.filter((c) => !c.test && !seen.has(c.id)));
  }, [history, live]);

  const dl = (format: 'txt' | 'md') => {
    const lang = prefs.readLang !== 'orig' ? prefs.readLang : '';
    runtime.client?.download(`/api/transcript/download?format=${format}&lang=${lang}`, `transcript.${format}`)
      .catch((e) => setError((e as Error).message));
  };

  return (
    <div>
      <div style={{ ...st.row, justifyContent: 'flex-end' }}>
        <span style={st.note}>{t('download')}:</span>
        <button type="button" style={st.btn()} onClick={() => dl('txt')}>{t('downloadTxt')}</button>
        <button type="button" style={st.btn()} onClick={() => dl('md')}>{t('downloadMd')}</button>
      </div>
      {error && <div style={st.errorBox}>{error}</div>}
      {all.length === 0 && <p style={st.note}>{t('noTranscript')}</p>}
      {all.map((c) => {
        const { text } = captionText(c, prefs.readLang);
        return (
          <div key={String(c.id)} dir={dominantDir(text)} style={{ margin: '0 0 6px', fontSize: 13 }}>
            <span style={{ color: st.C.muted, fontSize: 11 }}>{new Date(c.ts).toLocaleTimeString()} </span>
            <b><bdi>{c.speaker}</bdi>:</b> {text}
          </div>
        );
      })}
    </div>
  );
}
