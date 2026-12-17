"""Force whatever the model returned into exactly the shape the renderers expect."""
from __future__ import annotations

import re

KEEP_UNTRANSLATED = ("due_date", "at")


def s(v, n: int = 1200) -> str:
    if v is None or isinstance(v, (dict, list)):
        return ""
    return " ".join(str(v).split())[:n]


def objs(items, fields, most: int) -> list[dict]:
    out = []
    for x in (items if isinstance(items, list) else [])[:most]:
        if isinstance(x, dict):
            o = {f: s(x.get(f)) for f in fields}
            if any(o.values()):
                out.append(o)
    return out


def strs(v, most: int, n: int = 260) -> list[str]:
    return [s(x, n) for x in (v if isinstance(v, list) else []) if s(x)][:most]


def normalize(d, people: list[str]) -> dict:
    d = d if isinstance(d, dict) else {}
    nmt = d.get("next_meeting") if isinstance(d.get("next_meeting"), dict) else {}
    out = {
        "title": s(d.get("title"), 90) or "Meeting",
        "subtitle": s(d.get("subtitle"), 140),
        "headline": s(d.get("headline"), 320),
        "takeaways": strs(d.get("takeaways"), 3),
        "objective": s(d.get("objective"), 700),
        "attendees": objs(d.get("attendees"), ("name", "role"), 60),
        "topics": objs(d.get("topics"), ("title", "summary", "outcome"), 12),
        "log": objs(d.get("log"), ("at", "speaker", "point"), 80),
        "decisions": objs(d.get("decisions"), ("text", "condition"), 20),
        "actions": objs(d.get("actions"), ("text", "owner", "due", "due_date"), 25),
        "pending": objs(d.get("pending"), ("text", "needed", "owner"), 15),
        "next_meeting": {f: s(nmt.get(f), 200) for f in ("date", "time", "purpose")},
    }
    if not out["attendees"]:
        out["attendees"] = [{"name": p, "role": ""} for p in people]
    for a in out["actions"]:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a["due_date"]):
            a["due_date"] = ""
    for e in out["log"]:
        e["at"] = e["at"].strip("[]")
    ins = d.get("insights") if isinstance(d.get("insights"), dict) else {}
    out["insights"] = {"considerations": objs(ins.get("considerations"), ("title", "text"), 6),
                       "questions": strs(ins.get("questions"), 6),
                       "agenda": objs(ins.get("agenda"), ("item", "purpose"), 6),
                       "glossary": objs(ins.get("glossary"), ("term", "meaning"), 8)}
    return out


def merge(base, translated):
    """Translated text where the translation has it; structure and dates always from `base`."""
    if isinstance(base, dict):
        tr = translated if isinstance(translated, dict) else {}
        return {k: (v if k in KEEP_UNTRANSLATED else merge(v, tr.get(k))) for k, v in base.items()}
    if isinstance(base, list):
        tr = translated if isinstance(translated, list) else []
        return [merge(v, tr[i] if i < len(tr) else None) for i, v in enumerate(base)]
    if isinstance(base, str):
        return translated.strip() if isinstance(translated, str) and translated.strip() else base
    return base


def is_empty(m: dict) -> bool:
    return not m.get("topics") and not m.get("log")
