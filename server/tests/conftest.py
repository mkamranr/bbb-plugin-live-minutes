"""Shared fixtures. Every test is offline: speech-to-text and the LLM are stubs."""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from live_minutes import config as cfgmod  # noqa: E402
from live_minutes.stt import Provider, SttResult  # noqa: E402

PROXY_KEY = "k" * 32


def make_cfg(**over):
    data = {
        "server": {"data_dir": "/tmp/lm-test", "timezone": "UTC"},
        "auth": {"mode": "proxy", "proxy_key": PROXY_KEY, "trusted_peers": ["127.0.0.1/32"]},
        "stt": {"default_profile": "main",
                "profiles": [{"id": "main", "type": "openai", "base_url": "http://stt.invalid/v1",
                              "models": ["m1", "m2"], "fallback": "backup"},
                             {"id": "backup", "type": "openai", "base_url": "http://stt2.invalid/v1",
                              "models": ["b1"]}],
                "segmenter": {"partials": False}},
        "llm": {"base_url": "http://llm.invalid/v1", "model": "test-model"},
        "rooms": {"translation_languages": ["ar"], "minutes_languages": ["en", "ar"]},
    }
    for k, v in over.items():
        data.setdefault(k, {}).update(v)
    return cfgmod.load(data=data)


class FakeStt(Provider):
    """Returns queued answers (or `default`), records every call."""

    def __init__(self, profile, default="Hello everyone, the budget is approved.", fail=False):
        super().__init__(profile)
        self.answers: list = []
        self.default = default
        self.fail = fail
        self.calls: list = []

    async def transcribe(self, pcm, language, candidates, model):
        self.calls.append({"len": len(pcm), "language": language, "candidates": candidates, "model": model})
        if self.fail:
            raise RuntimeError("engine down")
        a = self.answers.pop(0) if self.answers else (self.default, "en")
        return SttResult(a[0], a[1], f"fake:{model}")


class FakeLlm:
    """Stands in for live_minutes.llm.Llm, answering by the system prompt it receives."""

    configured = True

    def __init__(self):
        self.calls: list = []
        self.systems: list = []
        self.minutes_reply = json.dumps(MINUTES_EN)
        self.translate_reply = json.dumps(MINUTES_AR)
        self.fail_translate = False

    def chat(self, system, user, max_tokens=4000, temperature=None):
        self.calls.append(("chat", system[:80], len(user)))
        self.systems.append(system)
        if system.startswith("You translate structured meeting minutes"):
            if self.fail_translate:
                raise RuntimeError("translation model down")
            return self.translate_reply
        if system.startswith("You take detailed factual notes"):
            return "[00:00:01] A: notes of a part"
        return self.minutes_reply

    async def achat(self, system, user, max_tokens=600, temperature=None, timeout=None):
        self.calls.append(("achat", system[:40], user))
        req = json.loads(user)
        return json.dumps({k: f"<{k}> {req['sentence']}" for k in req["translate_to"]})


MINUTES_EN = {
    "title": "Budget review", "subtitle": "Q3 budget", "headline": "The budget was approved.",
    "takeaways": ["Budget approved", "Hiring paused", "Review in May"], "objective": "Review the budget.",
    "attendees": [{"name": "Alice", "role": "chaired"}],
    "topics": [{"title": "Budget", "summary": "The budget was discussed.", "outcome": "agreed"}],
    "log": [{"at": "[00:00:05]", "speaker": "Alice", "point": "Alice proposed approval."}],
    "decisions": [{"text": "Approve the Q3 budget", "condition": ""}],
    "actions": [{"text": "Send the report", "owner": "Bob", "due": "1 May", "due_date": "2026-05-01"},
                {"text": "Check vendors", "owner": "", "due": "soon", "due_date": "next week"}],
    "pending": [], "next_meeting": {"date": "", "time": "", "purpose": ""},
    "insights": {"considerations": [{"title": "Cash flow", "text": "Watch it."}], "questions": ["Q?"],
                 "agenda": [], "glossary": []},
}
MINUTES_AR = {
    "title": "مراجعة الميزانية", "subtitle": "ميزانية الربع الثالث", "headline": "تمت الموافقة على الميزانية.",
    "takeaways": ["الموافقة", "إيقاف التوظيف", "مراجعة في مايو"], "objective": "مراجعة الميزانية.",
    "attendees": [{"name": "Alice", "role": "ترأست"}],
    "topics": [{"title": "الميزانية", "summary": "نوقشت الميزانية.", "outcome": "تمت الموافقة"}],
    "log": [{"at": "CHANGED", "speaker": "Alice", "point": "اقترحت أليس الموافقة."}],
    "decisions": [{"text": "اعتماد الميزانية", "condition": ""}],
    "actions": [{"text": "إرسال التقرير", "owner": "Bob", "due": "1 مايو", "due_date": "1999-01-01"},
                {"text": "فحص الموردين", "owner": "", "due": "قريبا", "due_date": ""}],
    "pending": [], "next_meeting": {"date": "", "time": "", "purpose": ""},
    "insights": {"considerations": [{"title": "السيولة", "text": "راقبها."}], "questions": ["سؤال؟"],
                 "agenda": [], "glossary": []},
}


def tone(ms: int, amp: int = 6000, freq: float = 220.0) -> bytes:
    n = int(16000 * ms / 1000)
    t = np.arange(n) / 16000
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.int16).tobytes()


def silence(ms: int) -> bytes:
    return b"\x00\x00" * int(16000 * ms / 1000)


@pytest.fixture
def cfg():
    return make_cfg()


def proxy_headers(user="u1", name="Alice", meeting="int-1", ext="room-1", moderator=True, key=PROXY_KEY,
                  online="true", origin="https://bbb.example.org"):
    return {"x-lm-proxy-key": key, "x-bbb-user-id": user, "x-bbb-user-name": name, "x-bbb-meeting-id": meeting,
            "x-bbb-meeting-ext-id": ext, "x-bbb-meeting-name": "Weekly%20sync",
            "x-bbb-user-moderator": "true" if moderator else "false", "x-bbb-user-online": online,
            "origin": origin, "host": "bbb.example.org"}
