// Minutes inside BigBlueButton: this meeting's drafts, finals of earlier
// sessions of the same room, the document itself and its downloads.
import * as React from 'react';
import { useCallback, useEffect, useState } from 'react';
import { dominantDir, langDir } from '../lib/dir';
import { useT } from '../lib/i18n';
import { runtime } from '../lib/runtime';
import { useStore } from '../lib/store';
import { MinutesDoc, MinutesFull, MinutesSummary } from '../lib/types';
import * as st from './styles';

const fmtDate = (sec: number | null) => (sec ? new Date(sec * 1000).toLocaleString() : '');

function StatusChip({ m }: { m: MinutesSummary }) {
  const t = useT();
  const color = m.status === 'done' ? st.C.ok : m.status === 'error' ? st.C.danger
    : m.status === 'skipped' ? st.C.muted : st.C.warn;
  const text = m.status === 'done' ? (m.kind === 'draft' ? t('draft') : t('final'))
    : m.status === 'queued' ? t('queued') : m.status === 'writing' ? t('writing')
      : m.status === 'error' ? t('error') : t('skipped');
  return <span style={st.chip(color)}>{text}</span>;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (<><h3 style={st.h2}>{title}</h3>{children}</>);
}

function Bullets({ items }: { items: string[] }) {
  return <ul style={{ margin: '2px 0 6px', paddingInlineStart: 18 }}>{items.map((x, i) => <li key={i} dir={dominantDir(x)}>{x}</li>)}</ul>;
}

function Table({ head, rows }: { head: string[]; rows: string[][] }) {
  return (
    <table style={st.table}>
      {head.some(Boolean) && <thead><tr>{head.map((h, i) => <th key={i} style={{ ...st.cell, background: st.C.soft }}>{h}</th>)}</tr></thead>}
      <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} style={st.cell} dir={dominantDir(c)}>{c}</td>)}</tr>)}</tbody>
    </table>
  );
}

export function MinutesView({ doc, lang }: { doc: MinutesDoc; lang: string }): React.ReactElement {
  const t = useT();
  const ins = doc.insights;
  return (
    <div dir={langDir(lang)} lang={lang}>
      <h2 style={{ fontSize: 18, margin: '4px 0' }}>{doc.title}</h2>
      {doc.subtitle && <div style={st.note}>{doc.subtitle}</div>}
      {doc.headline && <p style={{ fontWeight: 600 }}>{doc.headline}</p>}
      {doc.objective && <Section title={t('objective')}><p>{doc.objective}</p></Section>}
      {doc.takeaways.length > 0 && <Section title={t('takeaways')}><Bullets items={doc.takeaways} /></Section>}
      {doc.attendees.length > 0 && (
        <Section title={t('attendees')}><Bullets items={doc.attendees.map((a) => (a.role ? `${a.name} - ${a.role}` : a.name))} /></Section>
      )}
      {doc.topics.length > 0 && (
        <Section title={t('topics')}>
          {doc.topics.map((tp, i) => (
            <div key={i} style={st.card}>
              <div style={{ fontWeight: 600 }}>{i + 1}. {tp.title}</div>
              <p style={{ margin: '4px 0' }}>{tp.summary}</p>
              {tp.outcome && <div style={st.note}>{t('outcome')}: {tp.outcome}</div>}
            </div>
          ))}
        </Section>
      )}
      {doc.decisions.length > 0 && (
        <Section title={t('decisions')}><Bullets items={doc.decisions.map((d) => (d.condition ? `${d.text} (${d.condition})` : d.text))} /></Section>
      )}
      {doc.actions.length > 0 && (
        <Section title={t('actions')}>
          <Table head={[t('actions'), t('owner'), t('due')]} rows={doc.actions.map((a) => [a.text, a.owner, a.due_date || a.due])} />
        </Section>
      )}
      {doc.pending.length > 0 && (
        <Section title={t('pending')}>
          <Table head={[t('pending'), t('needed'), t('owner')]} rows={doc.pending.map((p) => [p.text, p.needed, p.owner])} />
        </Section>
      )}
      {Object.values(doc.next_meeting).some(Boolean) && (
        <Section title={t('nextMeeting')}>
          <p>{[doc.next_meeting.date, doc.next_meeting.time, doc.next_meeting.purpose].filter(Boolean).join(' - ')}</p>
        </Section>
      )}
      {(ins.considerations.length + ins.questions.length + ins.agenda.length + ins.glossary.length) > 0 && (
        <Section title={t('insights')}>
          {ins.considerations.length > 0 && <><h4 style={st.h3}>{t('considerations')}</h4><Bullets items={ins.considerations.map((c) => `${c.title}: ${c.text}`)} /></>}
          {ins.questions.length > 0 && <><h4 style={st.h3}>{t('questions')}</h4><Bullets items={ins.questions} /></>}
          {ins.agenda.length > 0 && <><h4 style={st.h3}>{t('agenda')}</h4><Bullets items={ins.agenda.map((a) => (a.purpose ? `${a.item} - ${a.purpose}` : a.item))} /></>}
          {ins.glossary.length > 0 && <><h4 style={st.h3}>{t('glossary')}</h4><Bullets items={ins.glossary.map((g) => `${g.term}: ${g.meaning}`)} /></>}
        </Section>
      )}
      {doc.log.length > 0 && (
        <Section title={t('log')}><Table head={['', '', '']} rows={doc.log.map((e) => [e.at, e.speaker, e.point])} /></Section>
      )}
    </div>
  );
}

function Detail({ id, onBack }: { id: number; onBack: () => void }) {
  const t = useT();
  const tick = useStore((s) => s.minutesTick);
  const session = useStore((s) => s.session);
  const [m, setM] = useState<MinutesFull | null>(null);
  const [lang, setLang] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    runtime.client?.api<MinutesFull>('GET', `/api/minutes/${id}`)
      .then((r) => { setM(r); setLang((l) => (l && r.data?.minutes[l] ? l : Object.keys(r.data?.minutes || {})[0] || '')); })
      .catch((e) => setError((e as Error).message));
  }, [id, tick]);

  const dl = (format: string) => {
    runtime.client?.download(`/api/minutes/${id}/download?format=${format}&lang=${lang}`, `minutes-${lang}.${format}`)
      .catch((e) => setError((e as Error).message));
  };
  const regen = () => {
    runtime.client?.api('POST', `/api/minutes/${id}/regenerate`).then(onBack)
      .catch((e) => setError((e as Error).message));
  };

  return (
    <div>
      <div style={{ ...st.row, justifyContent: 'space-between' }}>
        <button type="button" style={st.btn()} onClick={onBack}>{t('back')}</button>
        {m && <StatusChip m={m} />}
      </div>
      {error && <div style={st.errorBox}>{error}</div>}
      {m?.error && <div style={st.note}>{m.error}</div>}
      {m?.data && (
        <>
          <div style={{ ...st.row, margin: '8px 0' }}>
            {Object.keys(m.data.minutes).length > 1 && Object.keys(m.data.minutes).map((l) => (
              <button key={l} type="button" style={st.btn(l === lang ? 'primary' : 'plain')} onClick={() => setLang(l)}>
                {session?.languages[l] || l}
              </button>
            ))}
          </div>
          <div style={st.row}>
            <span style={st.note}>{t('download')}:</span>
            <button type="button" style={st.btn()} onClick={() => dl('docx')}>{t('downloadDocx')}</button>
            {session?.features.pdf && <button type="button" style={st.btn()} onClick={() => dl('pdf')}>{t('downloadPdf')}</button>}
            <button type="button" style={st.btn()} onClick={() => dl('md')}>{t('downloadMd')}</button>
            {session?.user.moderator && <button type="button" style={st.btn()} onClick={regen}>{t('regenerate')}</button>}
          </div>
          {lang && m.data.minutes[lang] && <MinutesView doc={m.data.minutes[lang]} lang={lang} />}
        </>
      )}
    </div>
  );
}

export function MinutesTab(): React.ReactElement {
  const t = useT();
  const tick = useStore((s) => s.minutesTick);
  const session = useStore((s) => s.session);
  const [items, setItems] = useState<MinutesSummary[]>([]);
  const [canRead, setCanRead] = useState(true);
  const [open, setOpen] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    runtime.client?.api<{ items: MinutesSummary[]; canRead: boolean }>('GET', '/api/minutes')
      .then((r) => { setItems(r.items); setCanRead(r.canRead); })
      .catch((e) => setError((e as Error).message));
  }, []);
  useEffect(load, [load, tick]);
  // a status change for a row we have arrives as a websocket "minutes" event (tick);
  // poll as a safety net only while something is being written
  useEffect(() => {
    if (!items.some((i) => i.status === 'queued' || i.status === 'writing')) return undefined;
    const id = window.setInterval(load, 10000);
    return () => window.clearInterval(id);
  }, [items, load]);

  if (open !== null) return <Detail id={open} onBack={() => { setOpen(null); load(); }} />;
  if (!canRead) return <p style={st.note}>{t('minutesHidden')}</p>;

  const generate = async () => {
    setBusy(true);
    setError('');
    try {
      await runtime.client?.api('POST', '/api/minutes');
      load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const current = items.filter((i) => i.current);
  const previous = items.filter((i) => !i.current);
  const row = (m: MinutesSummary) => (
    <button key={m.id} type="button" onClick={() => m.status === 'done' && setOpen(m.id)}
      style={{ ...st.card, display: 'block', width: '100%', textAlign: 'start', cursor: m.status === 'done' ? 'pointer' : 'default' }}
    >
      <div style={{ ...st.row, justifyContent: 'space-between' }}>
        <span dir={dominantDir(m.meetingName)}>{m.meetingName || t('thisMeeting')}</span>
        <StatusChip m={m} />
      </div>
      <div style={st.note}>{fmtDate(m.meetingStarted || m.created)}</div>
      {m.status !== 'done' && m.error && <div style={st.note}>{m.error}</div>}
    </button>
  );

  return (
    <div>
      {session && !session.features.minutes && <p style={st.note}>{t('minutesUnavailable')}</p>}
      {session?.user.moderator && session.features.minutes && (
        <button type="button" style={st.btn('primary')} disabled={busy} onClick={generate}>{t('generateNow')}</button>
      )}
      {error && <div style={st.errorBox}>{error}</div>}
      {items.length === 0 && <p style={st.note}>{t('noMinutes')}</p>}
      {current.length > 0 && <h3 style={st.h2}>{t('thisMeeting')}</h3>}
      {current.map(row)}
      {previous.length > 0 && <h3 style={st.h2}>{t('previousMeetings')}</h3>}
      {previous.map(row)}
    </div>
  );
}
