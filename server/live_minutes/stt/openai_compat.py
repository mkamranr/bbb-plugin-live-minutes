"""Any OpenAI-compatible speech-to-text endpoint: POST {base_url}/audio/transcriptions.

Works with OpenAI, Groq, Azure OpenAI (via a compatible gateway), vLLM,
speaches / faster-whisper-server, whisper.cpp's server and similar.

Profile options: base_url (required, e.g. https://api.openai.com/v1),
api_key, timeout (s, default 30), max_concurrency (default 4),
response_format (default verbose_json; use json if the server rejects it),
extra_fields (dict of extra form fields sent with every request).
"""
from __future__ import annotations

import asyncio

import httpx

from ..audio import wav_bytes
from . import Provider, SttResult


def parse_reply(data) -> tuple[str, str]:
    """(text, language) from the many reply shapes these servers use."""
    if isinstance(data, str):
        return data.strip(), ""
    if not isinstance(data, dict):
        return "", ""
    lang = str(data.get("language") or data.get("detected_language") or "")
    text = data.get("text")
    if not text and isinstance(data.get("segments"), list):
        text = " ".join(str(s.get("text", "")).strip() for s in data["segments"] if isinstance(s, dict))
    if not text and isinstance(data.get("result"), dict):
        return parse_reply(data["result"])
    return str(text or "").strip(), lang[:16].lower()


class OpenAICompatProvider(Provider):
    def __init__(self, profile, http: httpx.AsyncClient | None = None):
        super().__init__(profile)
        o = profile.options
        self.base_url = str(o.get("base_url") or "").rstrip("/")
        if not self.base_url:
            raise ValueError(f"stt profile {profile.id}: base_url is required")
        self.api_key = str(o.get("api_key") or "")
        self.timeout = float(o.get("timeout") or 30)
        self.response_format = str(o.get("response_format") or "verbose_json")
        self.extra = {str(k): str(v) for k, v in (o.get("extra_fields") or {}).items()}
        self.sem = asyncio.Semaphore(max(1, int(o.get("max_concurrency") or 4)))
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, connect=5.0))
        self._own_http = http is None

    async def transcribe(self, pcm, language, candidates, model):
        form = {"model": model, "response_format": self.response_format, **self.extra}
        if language:
            form["language"] = language
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        async with self.sem:
            r = await self.http.post(self.base_url + "/audio/transcriptions", headers=headers,
                                     files={"file": ("utterance.wav", wav_bytes(pcm), "audio/wav")},
                                     data=form, timeout=self.timeout)
        if r.status_code >= 400:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
        try:
            payload = r.json()
        except ValueError:
            payload = r.text
        text, lang = parse_reply(payload)
        return SttResult(text, lang or language, f"{self.profile.id}:{model}")

    async def health(self):
        return {"ok": True, "base_url": self.base_url}

    async def close(self):
        if self._own_http:
            await self.http.aclose()
