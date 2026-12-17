// Per-participant preferences, kept in this browser only.
import { useSyncExternalStore } from 'react';

export interface Prefs {
  show: boolean | null; // null = the admin default (showSubtitlesByDefault)
  readLang: string; // 'orig' or a language code
  speak: string; // '' = detect
  size: 's' | 'm' | 'l';
  transcribeMe: boolean;
}

const KEY = 'liveMinutes.prefs.v1';
const DEFAULTS: Prefs = { show: null, readLang: 'orig', speak: '', size: 'm', transcribeMe: true };

export function parsePrefs(raw: string | null): Prefs {
  try {
    const p = JSON.parse(raw || '{}');
    return {
      show: typeof p.show === 'boolean' ? p.show : null,
      readLang: typeof p.readLang === 'string' && p.readLang ? p.readLang : 'orig',
      speak: typeof p.speak === 'string' ? p.speak : '',
      size: ['s', 'm', 'l'].includes(p.size) ? p.size : 'm',
      transcribeMe: typeof p.transcribeMe === 'boolean' ? p.transcribeMe : true,
    };
  } catch {
    return { ...DEFAULTS };
  }
}

function load(): Prefs {
  try {
    return parsePrefs(window.localStorage.getItem(KEY));
  } catch {
    return { ...DEFAULTS };
  }
}

let prefs = load();
const listeners = new Set<() => void>();

export function getPrefs(): Prefs {
  return prefs;
}

export function setPrefs(patch: Partial<Prefs>): void {
  prefs = { ...prefs, ...patch };
  try {
    window.localStorage.setItem(KEY, JSON.stringify(prefs));
  } catch {
    // private mode or storage full: preferences last for this page only
  }
  listeners.forEach((l) => l());
}

export function usePrefs(): Prefs {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l); },
    () => prefs,
  );
}
