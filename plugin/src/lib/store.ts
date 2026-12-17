// One tiny global store shared by every React root the plugin creates
// (BigBlueButton renders the subtitle bar and the side panel as separate roots,
// so React context cannot be shared between them).
import { useSyncExternalStore } from 'react';
import { Caption, LivePartial, RoomState, Session } from './types';

export type ConnState = 'idle' | 'connecting' | 'open' | 'closed' | 'refused' | 'ended';

export interface State {
  conn: ConnState;
  error: string;
  session: Session | null;
  room: RoomState | null;
  captions: Caption[]; // the latest live captions, newest last (bounded)
  partials: Record<string, LivePartial>;
  minutesTick: number; // bumped whenever the server reports a minutes status change
  micOn: boolean;
  micError: string;
  locale: string;
  panelOpen: boolean;
}

export const MAX_CAPTIONS = 300;

let state: State = {
  conn: 'idle',
  error: '',
  session: null,
  room: null,
  captions: [],
  partials: {},
  minutesTick: 0,
  micOn: false,
  micError: '',
  locale: 'en',
  panelOpen: false,
};

const listeners = new Set<() => void>();

export function getState(): State {
  return state;
}

export function setState(patch: Partial<State> | ((s: State) => Partial<State>)): void {
  const p = typeof patch === 'function' ? patch(state) : patch;
  state = { ...state, ...p };
  listeners.forEach((l) => l());
}

export function subscribe(l: () => void): () => void {
  listeners.add(l);
  return () => listeners.delete(l);
}

export function useStore<T>(select: (s: State) => T): T {
  return useSyncExternalStore(subscribe, () => select(state));
}

// ---- caption reducers (pure, unit-tested) ---------------------------------------
export function addCaption(list: Caption[], c: Caption, max = MAX_CAPTIONS): Caption[] {
  if (list.some((x) => x.id === c.id)) return list;
  const next = list.concat([c]);
  return next.length > max ? next.slice(next.length - max) : next;
}

export function addTranslation(list: Caption[], id: string | number, tr: Record<string, string>): Caption[] {
  return list.map((x) => (x.id === id ? { ...x, tr: { ...x.tr, ...tr } } : x));
}

export function captionText(c: Caption, lang: string): { text: string; translated: boolean } {
  if (lang && lang !== 'orig' && lang !== c.lang && c.tr[lang]) return { text: c.tr[lang], translated: true };
  return { text: c.text, translated: false };
}
