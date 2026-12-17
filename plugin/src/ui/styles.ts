import * as React from 'react';

type S = React.CSSProperties;

export const C = {
  text: '#1f2933',
  muted: '#616e7c',
  line: '#d9dee4',
  soft: '#f3f5f7',
  accent: '#0f70d7',
  danger: '#c62828',
  ok: '#2e7d32',
  warn: '#b26a00',
};

export const panel: S = {
  display: 'flex', flexDirection: 'column', height: '100%', color: C.text,
  fontSize: 14, fontFamily: 'inherit', overflow: 'hidden',
};
export const header: S = { padding: '10px 12px 6px', borderBottom: `1px solid ${C.line}` };
export const tabs: S = { display: 'flex', gap: 2, padding: '0 8px', borderBottom: `1px solid ${C.line}` };
export const tab = (active: boolean): S => ({
  flex: 1, padding: '8px 4px', border: 'none', background: 'none', cursor: 'pointer', fontSize: 13,
  color: active ? C.accent : C.muted, borderBottom: `2px solid ${active ? C.accent : 'transparent'}`,
  fontWeight: active ? 600 : 400,
});
export const body: S = { flex: 1, overflowY: 'auto', padding: 12 };
export const row: S = { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' };
export const btn = (kind: 'primary' | 'plain' | 'danger' = 'plain'): S => ({
  padding: '6px 12px', borderRadius: 6, cursor: 'pointer', fontSize: 13,
  border: `1px solid ${kind === 'primary' ? C.accent : kind === 'danger' ? C.danger : C.line}`,
  background: kind === 'primary' ? C.accent : '#fff',
  color: kind === 'primary' ? '#fff' : kind === 'danger' ? C.danger : C.text,
});
export const chip = (color: string): S => ({
  display: 'inline-flex', alignItems: 'center', gap: 6, padding: '2px 8px', borderRadius: 12,
  fontSize: 12, color, border: `1px solid ${color}`, background: '#fff',
});
export const dot = (color: string): S => ({
  width: 8, height: 8, borderRadius: 4, background: color, display: 'inline-block',
});
export const label: S = { display: 'block', fontSize: 12, color: C.muted, margin: '10px 0 4px' };
export const input: S = {
  width: '100%', boxSizing: 'border-box', padding: '6px 8px', borderRadius: 6,
  border: `1px solid ${C.line}`, fontSize: 13, background: '#fff', color: C.text,
};
export const h2: S = { fontSize: 15, margin: '14px 0 6px', color: '#0b3d62' };
export const h3: S = { fontSize: 13, margin: '10px 0 4px' };
export const note: S = { fontSize: 12, color: C.muted, margin: '6px 0' };
export const errorBox: S = {
  fontSize: 12, color: C.danger, background: '#fdecea', borderRadius: 6, padding: '6px 8px', margin: '6px 0',
};
export const card: S = {
  border: `1px solid ${C.line}`, borderRadius: 8, padding: '8px 10px', margin: '6px 0', background: '#fff',
};
export const table: S = { width: '100%', borderCollapse: 'collapse', fontSize: 12, margin: '4px 0 8px' };
export const cell: S = { border: `1px solid ${C.line}`, padding: '4px 6px', verticalAlign: 'top', textAlign: 'start' };
