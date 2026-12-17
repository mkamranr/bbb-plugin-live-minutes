// Settings inside BigBlueButton: personal subtitle preferences for everyone,
// and the room's speech-to-text / translation / minutes settings for moderators.
import * as React from 'react';
import { useEffect, useState } from 'react';
import { useT } from '../lib/i18n';
import { setPrefs, usePrefs } from '../lib/prefs';
import { runtime } from '../lib/runtime';
import { setState, useStore } from '../lib/store';
import { RoomSettings, Session } from '../lib/types';
import * as st from './styles';

function LangPicker({ value, onChange, languages, limit }: {
  value: string[]; onChange: (v: string[]) => void; languages: Record<string, string>; limit?: number;
}) {
  const t = useT();
  const free = Object.entries(languages).filter(([code]) => !value.includes(code));
  return (
    <div>
      <div style={st.row}>
        {value.map((code) => (
          <span key={code} style={st.chip(st.C.accent)}>
            {languages[code] || code}
            <button type="button" aria-label={`${t('remove')} ${languages[code] || code}`}
              style={{ border: 'none', background: 'none', cursor: 'pointer', color: st.C.accent, padding: 0 }}
              onClick={() => onChange(value.filter((v) => v !== code))}
            >
              ×
            </button>
          </span>
        ))}
      </div>
      {(!limit || value.length < limit) && (
        <select style={{ ...st.input, marginTop: 6 }} value="" onChange={(e) => e.target.value && onChange([...value, e.target.value])}>
          <option value="">{t('addLanguage')}</option>
          {free.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
        </select>
      )}
    </div>
  );
}

function Check({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: React.ReactNode }) {
  return (
    <label style={{ ...st.row, margin: '8px 0', cursor: 'pointer', flexWrap: 'nowrap', alignItems: 'flex-start' }}>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} style={{ marginTop: 3 }} />
      <span>{children}</span>
    </label>
  );
}

function RoomSettingsForm({ session }: { session: Session }) {
  const t = useT();
  const [s, setS] = useState<RoomSettings | null>(session.settings);
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const [test, setTest] = useState('');
  useEffect(() => setS(session.settings), [session.settings]);
  if (!s || !session.profiles) return null;
  const profile = session.profiles.find((p) => p.id === s.stt_profile) || session.profiles[0];
  const set = (patch: Partial<RoomSettings>) => { setS({ ...s, ...patch }); setMsg(''); };

  const save = async () => {
    setError('');
    try {
      const r = await runtime.client!.api<{ settings: RoomSettings }>('PUT', '/api/room/settings', s);
      setS(r.settings);
      setState((g) => ({ session: g.session ? { ...g.session, settings: r.settings } : g.session }));
      setMsg(t('saved'));
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const testEngine = async () => {
    setTest('...');
    try {
      const r = await runtime.client!.api<{ ok: boolean; ms?: number; error?: string }>(
        'POST', '/api/stt/test', { profile: s.stt_profile, model: s.stt_model });
      setTest(r.ok ? t('engineOk', { ms: r.ms || 0 }) : t('engineFail', { error: r.error || '' }));
    } catch (e) {
      setTest(t('engineFail', { error: (e as Error).message }));
    }
  };

  return (
    <div>
      <h3 style={st.h2}>{t('roomSettings')}</h3>
      <Check checked={s.auto_start} onChange={(v) => set({ auto_start: v })}>{t('autoStart')}</Check>

      <label style={st.label} htmlFor="lm-engine">{t('engine')}</label>
      <select id="lm-engine" style={st.input} value={s.stt_profile}
        onChange={(e) => {
          const p = session.profiles!.find((x) => x.id === e.target.value)!;
          set({ stt_profile: p.id, stt_model: p.default_model });
        }}
      >
        {session.profiles.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
      </select>
      <label style={st.label} htmlFor="lm-model">{t('model')}</label>
      <div style={{ ...st.row, flexWrap: 'nowrap' }}>
        <select id="lm-model" style={st.input} value={s.stt_model} onChange={(e) => set({ stt_model: e.target.value })}>
          {profile.models.map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
        <button type="button" style={st.btn()} onClick={testEngine}>{t('testEngine')}</button>
      </div>
      {test && <div style={st.note}>{test}</div>}

      <span style={st.label}>{t('spokenLanguages')}</span>
      <LangPicker value={s.spoken_languages} languages={session.languages} onChange={(v) => set({ spoken_languages: v })} />
      <div style={st.note}>{t('spokenHelp')}</div>

      <span style={st.label}>{t('translationLanguages')}</span>
      {session.features.translation
        ? <LangPicker value={s.translation_languages} languages={session.languages} limit={5} onChange={(v) => set({ translation_languages: v })} />
        : <div style={st.note}>{t('translationOff')}</div>}

      <span style={st.label}>{t('minutesLanguages')}</span>
      <LangPicker value={s.minutes_languages} languages={session.languages} limit={3} onChange={(v) => set({ minutes_languages: v })} />
      <Check checked={s.auto_minutes} onChange={(v) => set({ auto_minutes: v })}>{t('autoMinutes')}</Check>
      <Check checked={s.share_minutes_with_viewers} onChange={(v) => set({ share_minutes_with_viewers: v })}>{t('shareMinutes')}</Check>

      <label style={st.label} htmlFor="lm-extra">{t('extraInstructions')}</label>
      <textarea id="lm-extra" style={{ ...st.input, minHeight: 60 }} maxLength={2000} placeholder={t('extraPlaceholder')}
        value={s.extra_instructions} onChange={(e) => set({ extra_instructions: e.target.value })}
      />
      <div style={{ ...st.row, marginTop: 10 }}>
        <button type="button" style={st.btn('primary')} onClick={save}>{t('save')}</button>
        {msg && <span style={{ color: st.C.ok, fontSize: 12 }}>{msg}</span>}
      </div>
      {error && <div style={st.errorBox}>{error}</div>}
    </div>
  );
}

export function SettingsTab(): React.ReactElement {
  const t = useT();
  const prefs = usePrefs();
  const session = useStore((s) => s.session);
  const room = useStore((s) => s.room);
  const languages = session?.languages || {};
  const readable = room?.translationLanguages || [];
  const spoken = room?.spokenLanguages.length ? room.spokenLanguages : Object.keys(languages);
  const show = prefs.show === null ? runtime.admin.showSubtitlesByDefault : prefs.show;

  const update = (patch: Parameters<typeof setPrefs>[0]) => {
    setPrefs(patch);
    if ('readLang' in patch || 'speak' in patch) {
      const p = { ...prefs, ...patch };
      runtime.client?.setHello({ lang: p.readLang, speak: p.speak });
    }
  };

  return (
    <div>
      <h3 style={{ ...st.h2, marginTop: 0 }}>{t('mySettings')}</h3>
      <Check checked={show} onChange={(v) => update({ show: v })}>{t('showSubtitles')}</Check>
      <label style={st.label} htmlFor="lm-read">{t('readIn')}</label>
      <select id="lm-read" style={st.input} value={readable.includes(prefs.readLang) ? prefs.readLang : 'orig'}
        onChange={(e) => update({ readLang: e.target.value })}
      >
        <option value="orig">{t('original')}</option>
        {readable.map((code) => <option key={code} value={code}>{languages[code] || code}</option>)}
      </select>
      <label style={st.label} htmlFor="lm-speak">{t('iSpeak')}</label>
      <select id="lm-speak" style={st.input} value={prefs.speak} onChange={(e) => update({ speak: e.target.value })}>
        <option value="">{t('autoDetect')}</option>
        {spoken.map((code) => <option key={code} value={code}>{languages[code] || code}</option>)}
      </select>
      <label style={st.label} htmlFor="lm-size">{t('textSize')}</label>
      <select id="lm-size" style={st.input} value={prefs.size} onChange={(e) => update({ size: e.target.value as 's' | 'm' | 'l' })}>
        <option value="s">{t('small')}</option>
        <option value="m">{t('medium')}</option>
        <option value="l">{t('large')}</option>
      </select>
      <Check checked={prefs.transcribeMe} onChange={(v) => update({ transcribeMe: v })}>
        {t('transcribeMe')}
        <div style={st.note}>{t('transcribeMeHelp')}</div>
      </Check>
      <button type="button" style={st.btn()} onClick={() => runtime.client?.send({ type: 'test' })}>{t('sendTest')}</button>
      {session?.user.moderator && <RoomSettingsForm session={session} />}
      {session && <p style={{ ...st.note, marginTop: 16 }}>{t('version', { v: session.version })}</p>}
    </div>
  );
}
