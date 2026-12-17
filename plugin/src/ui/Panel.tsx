// The side panel: status, then Live / Transcript / Minutes / Settings.
import * as React from 'react';
import { useEffect, useRef, useState } from 'react';
import { dominantDir } from '../lib/dir';
import { uiLang, useT } from '../lib/i18n';
import { usePrefs } from '../lib/prefs';
import { runtime } from '../lib/runtime';
import { captionText, useStore } from '../lib/store';
import { MinutesTab } from './MinutesTab';
import { SettingsTab } from './SettingsTab';
import * as st from './styles';
import { TranscriptTab } from './TranscriptTab';

type Tab = 'live' | 'transcript' | 'minutes' | 'settings';

function Status() {
  const t = useT();
  const conn = useStore((s) => s.conn);
  const room = useStore((s) => s.room);
  const me = useStore((s) => s.session?.user);
  const micOn = useStore((s) => s.micOn);
  const micError = useStore((s) => s.micError);
  const error = useStore((s) => s.error);
  const [busy, setBusy] = useState(false);
  const [fail, setFail] = useState('');

  const toggle = async () => {
    if (!runtime.client || !room) return;
    setBusy(true);
    setFail('');
    try {
      await runtime.client.api('POST', '/api/room/capture', { on: !room.capturing });
    } catch (e) {
      setFail((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  let line: React.ReactNode;
  if (conn === 'ended') line = t('ended');
  else if (conn === 'refused') line = <span style={{ color: st.C.danger }}>{t('refused')}</span>;
  else if (conn !== 'open') line = conn === 'closed' ? t('disconnected') : t('connecting');
  else if (room?.capturing) {
    line = <span style={st.chip(st.C.danger)}><span style={st.dot(st.C.danger)} />{t('transcribing')}</span>;
  } else line = <span style={st.chip(st.C.muted)}><span style={st.dot(st.C.muted)} />{t('notTranscribing')}</span>;

  return (
    <div style={st.header}>
      <div style={{ ...st.row, justifyContent: 'space-between' }}>
        <div>{line}</div>
        {me?.moderator && conn === 'open' && room && (
          <button type="button" style={st.btn(room.capturing ? 'danger' : 'primary')} disabled={busy} onClick={toggle}>
            {room.capturing ? t('stopTranscription') : t('startTranscription')}
          </button>
        )}
      </div>
      {conn === 'open' && room && (
        <div style={{ ...st.note, marginBottom: 0 }}>
          {t('people', { n: room.people })} · {t('speakers', { n: room.speakers })}
          {room.capturing && <> · {micOn ? t('micOn') : t('micOff')}</>}
          {!room.capturing && !me?.moderator && <> · {t('askModerator')}</>}
        </div>
      )}
      {micError && <div style={st.errorBox}>{t('micDenied')}: {micError}</div>}
      {(fail || error) && <div style={st.errorBox}>{fail || error}</div>}
    </div>
  );
}

function LiveTab() {
  const t = useT();
  const prefs = usePrefs();
  const captions = useStore((s) => s.captions);
  const partials = useStore((s) => s.partials);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }); }, [captions.length, partials]);
  const live = Object.values(partials);
  if (captions.length === 0 && live.length === 0) return <p style={st.note}>{t('waiting')}</p>;
  return (
    <div>
      {captions.slice(-60).map((c) => {
        const { text, translated } = captionText(c, prefs.readLang);
        return (
          <div key={String(c.id)} dir={dominantDir(text)} style={{ margin: '0 0 8px' }}>
            <div style={{ fontSize: 12, color: st.C.muted }}>
              <bdi>{c.speaker}</bdi> · {new Date(c.ts).toLocaleTimeString()}
            </div>
            <div>{text}</div>
            {translated && <div dir={dominantDir(c.text)} style={{ fontSize: 12, color: st.C.muted }}>{c.text}</div>}
          </div>
        );
      })}
      {live.map((p) => (
        <div key={`p-${p.speakerId}`} dir={dominantDir(p.text)} style={{ margin: '0 0 8px', fontStyle: 'italic', color: st.C.muted }}>
          <bdi>{p.speaker}</bdi>: {p.text}
        </div>
      ))}
      <div ref={end} />
    </div>
  );
}

export function Panel(): React.ReactElement {
  const t = useT();
  const locale = useStore((s) => s.locale);
  const [tab, setTab] = useState<Tab>('live');
  const names: [Tab, string][] = [['live', t('tabLive')], ['transcript', t('tabTranscript')],
    ['minutes', t('tabMinutes')], ['settings', t('tabSettings')]];
  return (
    <div style={st.panel} dir={uiLang(locale) === 'ar' ? 'rtl' : 'ltr'}>
      <Status />
      <div style={st.tabs} role="tablist">
        {names.map(([id, name]) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} style={st.tab(tab === id)}
            onClick={() => setTab(id)}
          >
            {name}
          </button>
        ))}
      </div>
      <div style={st.body}>
        {tab === 'live' && <LiveTab />}
        {tab === 'transcript' && <TranscriptTab />}
        {tab === 'minutes' && <MinutesTab />}
        {tab === 'settings' && <SettingsTab />}
      </div>
    </div>
  );
}
