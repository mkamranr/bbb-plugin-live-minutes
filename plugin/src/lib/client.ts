// Connection to the Live Minutes server, reached through BigBlueButton's own
// host at <serverPath> (nginx verifies the session token with bbb-web first).
import {
  addCaption, addTranslation, getState, setState,
} from './store';
import { Caption, RoomState, Session } from './types';

export type TokenGetter = () => string | undefined;

/** Read the session token at the moment it is needed - never cache it.
 *  BigBlueButton 3.0.30+/4.0 removes it from the URL and keeps it in sessionStorage,
 *  and it may not be there yet when the plugin first mounts. */
export function currentToken(sdkGetter?: TokenGetter): string {
  try {
    const fromSdk = sdkGetter ? sdkGetter() : undefined;
    if (fromSdk) return fromSdk;
  } catch {
    // fall through
  }
  const fromUrl = new URLSearchParams(window.location.search).get('sessionToken');
  if (fromUrl) return fromUrl;
  try {
    return window.sessionStorage.getItem('BBB_sessionToken') || '';
  } catch {
    return '';
  }
}

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const BACKOFF = [1000, 2000, 5000, 10000];

export class LiveClient {
  private ws: WebSocket | null = null;

  private attempt = 0;

  private timer: number | undefined;

  private stopped = false;

  private hello: Record<string, unknown> = {};

  private micOn = false;

  constructor(private base: string, private token: TokenGetter) {}

  url(path: string, ws = false): string {
    const origin = ws ? window.location.origin.replace(/^http/, 'ws') : window.location.origin;
    const sep = path.includes('?') ? '&' : '?';
    return `${origin}${this.base}${path}${sep}sessionToken=${encodeURIComponent(currentToken(this.token))}`;
  }

  // ---- REST ---------------------------------------------------------------------
  async api<T>(method: string, path: string, body?: unknown): Promise<T> {
    const r = await fetch(this.url(path), {
      method,
      credentials: 'same-origin',
      headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    const text = await r.text();
    let data: any = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = null; }
    if (!r.ok) throw new ApiError(r.status, (data && data.error) || `HTTP ${r.status}`);
    return data as T;
  }

  async download(path: string, filename: string): Promise<void> {
    const r = await fetch(this.url(path), { credentials: 'same-origin' });
    if (!r.ok) {
      let msg = `HTTP ${r.status}`;
      try { msg = (await r.json()).error || msg; } catch { /* not JSON */ }
      throw new ApiError(r.status, msg);
    }
    const blob = await r.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  }

  async loadSession(): Promise<Session> {
    const s = await this.api<Session>('GET', '/api/session');
    setState({ session: s, room: s.state });
    return s;
  }

  // ---- websocket ------------------------------------------------------------------
  connect(hello: Record<string, unknown>): void {
    this.hello = hello;
    this.stopped = false;
    this.open();
  }

  private open(): void {
    if (this.stopped) return;
    if (!currentToken(this.token)) {           // not written by BigBlueButton yet
      this.retry();
      return;
    }
    setState({ conn: 'connecting' });
    const ws = new WebSocket(this.url('/ws', true));
    ws.binaryType = 'arraybuffer';
    this.ws = ws;
    ws.onopen = () => {
      this.attempt = 0;
      setState({ conn: 'open', error: '' });
      this.send({ type: 'hello', ...this.hello });
      if (this.micOn) this.send({ type: 'mic', on: true });
      this.loadSession().catch(() => undefined);
    };
    ws.onmessage = (ev) => this.onMessage(ev.data);
    ws.onclose = (ev) => {
      this.ws = null;
      if (getState().conn === 'ended') return;
      if (ev.code === 4401 || ev.code === 4403) {
        setState({ conn: 'refused' });
        this.attempt = Math.min(this.attempt + 1, BACKOFF.length - 1);
        this.timer = window.setTimeout(() => this.open(), 30000);   // e.g. token rotated: try again later
        return;
      }
      setState({ conn: 'closed' });
      this.retry();
    };
  }

  private retry(): void {
    if (this.stopped) return;
    const wait = BACKOFF[Math.min(this.attempt, BACKOFF.length - 1)];
    this.attempt += 1;
    window.clearTimeout(this.timer);
    this.timer = window.setTimeout(() => this.open(), wait);
  }

  close(): void {
    this.stopped = true;
    window.clearTimeout(this.timer);
    if (this.ws) this.ws.close();
  }

  send(msg: Record<string, unknown>): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(msg));
  }

  sendAudio(buf: ArrayBuffer): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN && this.ws.bufferedAmount < 1_000_000) {
      this.ws.send(buf);
    }
  }

  setHello(patch: Record<string, unknown>): void {
    this.hello = { ...this.hello, ...patch };
    this.send({ type: 'prefs', ...this.hello });
  }

  setMic(on: boolean): void {
    if (on === this.micOn) return;
    this.micOn = on;
    this.send({ type: 'mic', on });
  }

  private onMessage(raw: unknown): void {
    if (typeof raw !== 'string') return;
    let m: any;
    try { m = JSON.parse(raw); } catch { return; }
    switch (m.type) {
      case 'state': {
        const { type, ...room } = m;
        setState({ room: room as RoomState });
        break;
      }
      case 'caption': {
        const c = m as Caption;
        setState((s) => {
          const partials = { ...s.partials };
          delete partials[c.speakerId];
          return { captions: addCaption(s.captions, c), partials };
        });
        break;
      }
      case 'caption_tr':
        setState((s) => ({ captions: addTranslation(s.captions, m.id, m.tr || {}) }));
        break;
      case 'partial':
        setState((s) => {
          const partials = { ...s.partials };
          if (m.text) partials[m.speakerId] = { ...m, at: Date.now() };
          else delete partials[m.speakerId];
          return { partials };
        });
        break;
      case 'minutes':
        setState((s) => ({ minutesTick: s.minutesTick + 1 }));
        break;
      case 'ended':
        setState({ conn: 'ended' });
        this.close();
        break;
      case 'error':
        setState({ error: String(m.message || '') });
        break;
      default:
        break;
    }
  }
}
