// Shapes exchanged with the Live Minutes server (see server/live_minutes/app.py).

export interface Caption {
  id: string | number;
  speakerId: string;
  speaker: string;
  lang: string;
  text: string;
  tr: Record<string, string>;
  ts: number; // ms since epoch
  test?: boolean;
}

export interface LivePartial {
  speakerId: string;
  speaker: string;
  lang: string;
  text: string;
  at: number;
}

export interface RoomState {
  capturing: boolean;
  people: number;
  speakers: number;
  translationLanguages: string[];
  spokenLanguages: string[];
  minutesLanguages: string[];
  translationEnabled: boolean;
}

export interface RoomSettings {
  auto_start: boolean;
  stt_profile: string;
  stt_model: string;
  spoken_languages: string[];
  translation_languages: string[];
  minutes_languages: string[];
  auto_minutes: boolean;
  share_minutes_with_viewers: boolean;
  extra_instructions: string;
}

export interface SttProfile {
  id: string;
  label: string;
  type: string;
  models: string[];
  default_model: string;
}

export interface Session {
  user: { id: string; name: string; moderator: boolean };
  meeting: { id: string; name: string };
  state: RoomState;
  settings: RoomSettings | null;
  profiles: SttProfile[] | null;
  languages: Record<string, string>;
  features: { translation: boolean; minutes: boolean; pdf: boolean };
  canReadMinutes: boolean;
  version: string;
}

export type MinutesStatus = 'queued' | 'writing' | 'done' | 'error' | 'skipped';

export interface MinutesSummary {
  id: number;
  meetingId: string;
  kind: 'draft' | 'final';
  status: MinutesStatus;
  langs: string[];
  error: string | null;
  created: number;
  updated: number;
  meetingName: string;
  meetingStarted: number | null;
  meetingEnded: number | null;
  current?: boolean;
}

export interface MinutesDoc {
  title: string;
  subtitle: string;
  headline: string;
  takeaways: string[];
  objective: string;
  attendees: { name: string; role: string }[];
  topics: { title: string; summary: string; outcome: string }[];
  log: { at: string; speaker: string; point: string }[];
  decisions: { text: string; condition: string }[];
  actions: { text: string; owner: string; due: string; due_date: string }[];
  pending: { text: string; needed: string; owner: string }[];
  next_meeting: { date: string; time: string; purpose: string };
  insights: {
    considerations: { title: string; text: string }[];
    questions: string[];
    agenda: { item: string; purpose: string }[];
    glossary: { term: string; meaning: string }[];
  };
}

export interface MinutesFull extends MinutesSummary {
  data: {
    meta: { started: number; ended: number; timezone: string; people: string[]; languages: string[] };
    minutes: Record<string, MinutesDoc>;
    notes: string[];
  } | null;
}
