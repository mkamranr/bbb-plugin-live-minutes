// The live client and plugin settings, shared with the separately rendered roots.
import type { LiveClient } from './client';

export interface AdminSettings {
  serverPath: string;
  showSubtitlesByDefault: boolean;
  showTranscriptionNotice: boolean;
}

export const DEFAULT_ADMIN: AdminSettings = {
  serverPath: '/bigbluebutton/live-minutes',
  showSubtitlesByDefault: true,
  showTranscriptionNotice: true,
};

/** Admin settings from bbb-html5.yml / create parameters, with safe defaults. */
export function adminSettings(raw: Record<string, unknown> | null | undefined): AdminSettings {
  const r = raw || {};
  const path = typeof r.serverPath === 'string' && /^\/[\w\-/.]*$/.test(r.serverPath)
    ? r.serverPath.replace(/\/+$/, '') : DEFAULT_ADMIN.serverPath;
  const bool = (v: unknown, d: boolean) => (typeof v === 'boolean' ? v : v === 'true' ? true : v === 'false' ? false : d);
  return {
    serverPath: path,
    showSubtitlesByDefault: bool(r.showSubtitlesByDefault, DEFAULT_ADMIN.showSubtitlesByDefault),
    showTranscriptionNotice: bool(r.showTranscriptionNotice, DEFAULT_ADMIN.showTranscriptionNotice),
  };
}

let client: LiveClient | null = null;
let admin: AdminSettings = DEFAULT_ADMIN;

export const runtime = {
  get client(): LiveClient | null { return client; },
  set client(c: LiveClient | null) { client = c; },
  get admin(): AdminSettings { return admin; },
  set admin(a: AdminSettings) { admin = a; },
};
