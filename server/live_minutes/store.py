"""SQLite storage: meetings, transcript lines, per-room settings and minutes.

One connection per call (sqlite3 is cheap to open, and calls come from both
the event loop and worker threads). WAL mode lets the minutes writer read
while subtitles are being stored.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS meetings (
  id TEXT PRIMARY KEY,               -- BBB internal meeting id (one per session)
  ext_id TEXT NOT NULL,              -- external meeting id (stable per room in Greenlight/LMS)
  name TEXT NOT NULL DEFAULT '',
  started REAL NOT NULL,
  ended REAL,
  participants TEXT NOT NULL DEFAULT '{}',   -- {user_id: {"name":..., "moderator": bool}}
  last_seen REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS meetings_ext ON meetings(ext_id, started);
CREATE TABLE IF NOT EXISTS utterances (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  meeting_id TEXT NOT NULL,
  ts REAL NOT NULL,
  user_id TEXT NOT NULL,
  speaker TEXT NOT NULL,
  lang TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL,
  tr TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS utt_meeting ON utterances(meeting_id, id);
CREATE TABLE IF NOT EXISTS room_settings (
  ext_id TEXT PRIMARY KEY,
  settings TEXT NOT NULL,
  updated REAL NOT NULL,
  updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS minutes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  meeting_id TEXT NOT NULL,
  ext_id TEXT NOT NULL,
  kind TEXT NOT NULL,                -- draft (during the meeting) | final (after it ended)
  status TEXT NOT NULL,              -- queued | writing | done | error | skipped
  langs TEXT NOT NULL DEFAULT '[]',
  data TEXT,                         -- {"meta": {...}, "minutes": {lang: {...}}}
  error TEXT,
  created REAL NOT NULL,
  updated REAL NOT NULL,
  requested_by TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS minutes_ext ON minutes(ext_id, created);
"""


class Store:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._mem = sqlite3.connect(":memory:", check_same_thread=False) if path == ":memory:" else None
        self._mem_lock = threading.Lock()
        with self.conn() as c:
            if not self._mem:
                c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self):
        if self._mem is not None:            # tests: one shared in-memory database
            with self._mem_lock:
                self._mem.row_factory = sqlite3.Row
                try:
                    yield self._mem
                    self._mem.commit()
                except Exception:
                    self._mem.rollback()
                    raise
            return
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    # ---- meetings ---------------------------------------------------------------
    def touch_meeting(self, mid: str, ext_id: str, name: str, user_id: str, user_name: str, moderator: bool):
        now = time.time()
        with self.conn() as c:
            row = c.execute("SELECT participants, ended FROM meetings WHERE id=?", (mid,)).fetchone()
            if row is None:
                parts = {user_id: {"name": user_name, "moderator": moderator}}
                c.execute("INSERT INTO meetings(id, ext_id, name, started, participants, last_seen) "
                          "VALUES (?,?,?,?,?,?)", (mid, ext_id, name, now, json.dumps(parts), now))
                return
            parts = json.loads(row["participants"] or "{}")
            old = parts.get(user_id) or {}
            parts[user_id] = {"name": user_name or old.get("name", ""),
                              "moderator": bool(moderator or old.get("moderator"))}
            c.execute("UPDATE meetings SET participants=?, last_seen=?, ended=NULL, "
                      "name=CASE WHEN ?<>'' THEN ? ELSE name END WHERE id=?",
                      (json.dumps(parts), now, name, name, mid))

    def seen(self, mid: str):
        with self.conn() as c:
            c.execute("UPDATE meetings SET last_seen=? WHERE id=?", (time.time(), mid))

    def meeting(self, mid: str) -> dict | None:
        with self.conn() as c:
            r = c.execute("SELECT * FROM meetings WHERE id=?", (mid,)).fetchone()
        return _meeting(r) if r else None

    def open_meetings(self) -> list[dict]:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM meetings WHERE ended IS NULL").fetchall()
        return [_meeting(r) for r in rows]

    def end_meeting(self, mid: str, when: float | None = None):
        with self.conn() as c:
            c.execute("UPDATE meetings SET ended=? WHERE id=? AND ended IS NULL", (when or time.time(), mid))

    # ---- transcript -------------------------------------------------------------
    def add_utterance(self, mid: str, ts: float, user_id: str, speaker: str, lang: str, text: str) -> int:
        with self.conn() as c:
            cur = c.execute("INSERT INTO utterances(meeting_id, ts, user_id, speaker, lang, text) "
                            "VALUES (?,?,?,?,?,?)", (mid, ts, user_id, speaker, lang, text))
            return int(cur.lastrowid)

    def set_translations(self, uid: int, tr: dict):
        with self.conn() as c:
            c.execute("UPDATE utterances SET tr=? WHERE id=?", (json.dumps(tr, ensure_ascii=False), uid))

    def utterances(self, mid: str, after: int = 0, limit: int = 5000) -> list[dict]:
        with self.conn() as c:
            rows = c.execute("SELECT id, ts, user_id, speaker, lang, text, tr FROM utterances "
                             "WHERE meeting_id=? AND id>? ORDER BY id LIMIT ?", (mid, after, limit)).fetchall()
        return [{"id": r["id"], "ts": r["ts"], "userId": r["user_id"], "speaker": r["speaker"],
                 "lang": r["lang"], "text": r["text"], "tr": json.loads(r["tr"] or "{}")} for r in rows]

    def count_utterances(self, mid: str) -> int:
        with self.conn() as c:
            return int(c.execute("SELECT COUNT(*) FROM utterances WHERE meeting_id=?", (mid,)).fetchone()[0])

    # ---- room settings ----------------------------------------------------------
    def room_settings(self, ext_id: str) -> dict:
        with self.conn() as c:
            r = c.execute("SELECT settings FROM room_settings WHERE ext_id=?", (ext_id,)).fetchone()
        return json.loads(r["settings"]) if r else {}

    def save_room_settings(self, ext_id: str, settings: dict, by: str):
        with self.conn() as c:
            c.execute("INSERT INTO room_settings(ext_id, settings, updated, updated_by) VALUES (?,?,?,?) "
                      "ON CONFLICT(ext_id) DO UPDATE SET settings=excluded.settings, updated=excluded.updated, "
                      "updated_by=excluded.updated_by",
                      (ext_id, json.dumps(settings, ensure_ascii=False), time.time(), by))

    # ---- minutes ----------------------------------------------------------------
    def new_minutes(self, mid: str, ext_id: str, kind: str, langs: list[str], by: str) -> int:
        now = time.time()
        with self.conn() as c:
            cur = c.execute("INSERT INTO minutes(meeting_id, ext_id, kind, status, langs, created, updated, "
                            "requested_by) VALUES (?,?,?,?,?,?,?,?)",
                            (mid, ext_id, kind, "queued", json.dumps(langs), now, now, by))
            return int(cur.lastrowid)

    def update_minutes(self, mins_id: int, status: str, data: dict | None = None, error: str | None = None):
        with self.conn() as c:
            if data is not None:
                c.execute("UPDATE minutes SET status=?, data=?, error=?, updated=? WHERE id=?",
                          (status, json.dumps(data, ensure_ascii=False), error, time.time(), mins_id))
            else:
                c.execute("UPDATE minutes SET status=?, error=?, updated=? WHERE id=?",
                          (status, error, time.time(), mins_id))

    def minutes(self, mins_id: int) -> dict | None:
        with self.conn() as c:
            r = c.execute("SELECT m.*, g.name AS meeting_name, g.started AS meeting_started, g.ended AS meeting_ended "
                          "FROM minutes m LEFT JOIN meetings g ON g.id=m.meeting_id WHERE m.id=?",
                          (mins_id,)).fetchone()
        return _minutes(r, with_data=True) if r else None

    def minutes_for_room(self, ext_id: str, limit: int = 50) -> list[dict]:
        with self.conn() as c:
            rows = c.execute("SELECT m.*, g.name AS meeting_name, g.started AS meeting_started, "
                             "g.ended AS meeting_ended FROM minutes m LEFT JOIN meetings g ON g.id=m.meeting_id "
                             "WHERE m.ext_id=? ORDER BY m.created DESC LIMIT ?", (ext_id, limit)).fetchall()
        return [_minutes(r, with_data=False) for r in rows]

    def busy_minutes(self, mid: str) -> bool:
        with self.conn() as c:
            return c.execute("SELECT 1 FROM minutes WHERE meeting_id=? AND status IN ('queued','writing')",
                             (mid,)).fetchone() is not None

    def unfinished_minutes(self) -> list[int]:
        with self.conn() as c:
            return [r[0] for r in c.execute("SELECT id FROM minutes WHERE status IN ('queued','writing')")]

    # ---- retention --------------------------------------------------------------
    def purge(self, older_than: float) -> int:
        with self.conn() as c:
            ids = [r[0] for r in c.execute("SELECT id FROM meetings WHERE ended IS NOT NULL AND ended<?",
                                           (older_than,))]
            for mid in ids:
                c.execute("DELETE FROM utterances WHERE meeting_id=?", (mid,))
                c.execute("DELETE FROM minutes WHERE meeting_id=?", (mid,))
                c.execute("DELETE FROM meetings WHERE id=?", (mid,))
        return len(ids)


def _meeting(r) -> dict:
    return {"id": r["id"], "ext_id": r["ext_id"], "name": r["name"], "started": r["started"],
            "ended": r["ended"], "participants": json.loads(r["participants"] or "{}"),
            "last_seen": r["last_seen"]}


def _minutes(r, with_data: bool) -> dict:
    d = {"id": r["id"], "meetingId": r["meeting_id"], "kind": r["kind"], "status": r["status"],
         "langs": json.loads(r["langs"] or "[]"), "error": r["error"], "created": r["created"],
         "updated": r["updated"], "meetingName": r["meeting_name"] or "",
         "meetingStarted": r["meeting_started"], "meetingEnded": r["meeting_ended"], "extId": r["ext_id"]}
    if with_data:
        d["data"] = json.loads(r["data"]) if r["data"] else None
    return d
