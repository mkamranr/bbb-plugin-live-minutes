"""Transcript -> minutes JSON in one or more languages.

Pipeline:
  1. build the record (meeting info + one line per sentence, [HH:MM:SS] speaker: text)
  2. very long records are condensed part by part into notes first
  3. the LLM writes the minutes JSON in the FIRST requested language
  4. normalise; if the model found nothing while people did speak, the spoken
     lines are written verbatim into the log - minutes are never silently empty
  5. every further language is a faithful JSON translation of step 4, merged so
     that structure, dates and times always come from the original
"""
from __future__ import annotations

import datetime as dt
import json
import logging
from zoneinfo import ZoneInfo

from ..langs import LANG_NAMES
from ..llm import Llm, extract_json
from . import prompt
from .normalize import is_empty, merge, normalize, s

log = logging.getLogger("live_minutes.minutes")


def hms(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def tzinfo(name: str):
    try:
        return ZoneInfo(name or "UTC")
    except Exception:  # noqa: BLE001 - unknown zone or no tz database
        log.warning("timezone %r unknown - using UTC", name)
        return dt.timezone.utc


def build_record(meeting: dict, utts: list[dict], tz) -> tuple[str, float, float, list[str]]:
    utts = sorted(utts, key=lambda u: u["ts"])
    start = float(meeting.get("started") or (utts[0]["ts"] if utts else 0))
    end = float(meeting.get("ended") or (utts[-1]["ts"] if utts else start))
    parts = meeting.get("participants") or {}
    people = sorted({p.get("name") or "" for p in parts.values()} | {u["speaker"] for u in utts} - {""})
    mods = sorted({p.get("name") for p in parts.values() if p.get("moderator") and p.get("name")})
    s0, e0 = dt.datetime.fromtimestamp(start, tz), dt.datetime.fromtimestamp(end, tz)
    lines = [
        "MEETING INFORMATION",
        f"Meeting: {meeting.get('name') or 'Meeting'}",
        f"Date: {s0.strftime('%d %B %Y')} ({s0.strftime('%A')})",
        f"Start: {s0.strftime('%H:%M')}   End: {e0.strftime('%H:%M')}   "
        f"Duration: {max(1, round((end - start) / 60))} minutes   Timezone: {s0.tzname()}",
        f"Participants: {', '.join(people) if people else 'Not specified'}",
        f"Moderators: {', '.join(mods) if mods else 'Not specified'}",
        "",
        "MEETING RECORD (times are HH:MM:SS since the meeting started)",
    ]
    for u in utts:
        txt = " ".join(str(u.get("text") or "").split())
        if txt:
            lines.append(f"[{hms(u['ts'] - start)}] {u['speaker'] or 'Speaker'}: {txt}")
    return "\n".join(lines), start, end, people


def spoken_log(utts: list[dict], start: float) -> list[dict]:
    """The transcript itself as log entries (fallback when the model found nothing)."""
    return [{"at": hms(u["ts"] - start), "speaker": u["speaker"] or "Speaker", "point": s(u["text"])}
            for u in sorted(utts, key=lambda u: u["ts"]) if s(u.get("text"))]


def _json_call(llm: Llm, system: str, user: str, max_tokens: int):
    reply = llm.chat(system, user, max_tokens=max_tokens)
    try:
        return extract_json(reply)
    except ValueError as e:                     # one retry, telling the model what went wrong
        reply = llm.chat(system, user + f"\n\nYOUR PREVIOUS REPLY WAS NOT VALID JSON ({e}). "
                         "Reply with the JSON object only.", max_tokens=max_tokens)
        return extract_json(reply)


def condense(llm: Llm, record: str, chunk_chars: int, max_tokens: int) -> str:
    head, _, body = record.partition("MEETING RECORD")
    if not body:
        return record
    parts, chunk, size = [], [], 0
    for ln in body.splitlines():
        chunk.append(ln)
        size += len(ln) + 1
        if size > chunk_chars:
            parts.append("\n".join(chunk))
            chunk, size = [], 0
    if chunk:
        parts.append("\n".join(chunk))
    notes = [llm.chat(prompt.NOTES, p, max_tokens=max(1500, max_tokens // 2)) for p in parts]
    log.info("long meeting: condensed %d characters into %d part notes", len(record), len(parts))
    return (head + "MEETING RECORD (condensed notes of each part, times since the meeting started)\n"
            + "\n\n".join(f"--- Part {i + 1} ---\n{n}" for i, n in enumerate(notes)))


def generate(llm: Llm, meeting: dict, utts: list[dict], langs: list[str], *, timezone: str = "UTC",
             insights: bool = True, extra_instructions: str = "", max_tokens: int = 8000,
             chunk_chars: int = 60000) -> dict:
    """{"meta": {...}, "minutes": {lang: minutes-dict}, "notes": [...]}."""
    langs = [lg for lg in langs if lg in LANG_NAMES] or ["en"]
    tz = tzinfo(timezone)
    record, start, end, people = build_record(meeting, utts, tz)
    if len(record) > int(chunk_chars * 1.5):
        record = condense(llm, record, chunk_chars, max_tokens)

    system = prompt.RULES
    if extra_instructions.strip():
        system += "\n\nADDITIONAL INSTRUCTIONS FROM THE MEETING ORGANISER\n" + extra_instructions.strip()[:2000]
    system += "\n\n" + prompt.CONTRACT + "\n" + (prompt.language_line(LANG_NAMES[langs[0]]))
    if not insights:
        system += "\n" + prompt.NO_INSIGHTS

    notes: list[str] = []
    first = normalize(_json_call(llm, system, record, max_tokens), people)
    if is_empty(first):
        spoken = spoken_log(utts, start)
        if spoken:
            first["log"] = spoken[:80]
            first["headline"] = ("No substantive discussion was identified; what was said is listed "
                                 "in the discussion log.")
            notes.append(f"the model found no substantive content - wrote {len(first['log'])} of "
                         f"{len(spoken)} spoken line(s) verbatim")
            log.warning("minutes for %s: %s", meeting.get("id"), notes[-1])
    if not insights:
        first["insights"] = {"considerations": [], "questions": [], "agenda": [], "glossary": []}

    out = {langs[0]: first}
    for lg in langs[1:]:
        try:
            tr = _json_call(llm, prompt.TRANSLATE.format(language=LANG_NAMES[lg]),
                            json.dumps(first, ensure_ascii=False), int(max_tokens * 1.3))
            out[lg] = merge(first, tr)
        except Exception as e:  # noqa: BLE001 - one failed language never loses the others
            notes.append(f"{LANG_NAMES[lg]} copy failed: {e}")
            log.error("minutes translation to %s failed: %s", lg, e)

    meta = {"meeting": meeting.get("name") or "Meeting", "meetingId": meeting.get("id"),
            "started": start, "ended": end, "timezone": str(timezone or "UTC"), "people": people,
            "utterances": len(utts), "generated": dt.datetime.now(dt.timezone.utc).timestamp(),
            "languages": list(out)}
    return {"meta": meta, "minutes": out, "notes": notes}
