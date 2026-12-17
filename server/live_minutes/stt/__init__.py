"""Speech-to-text: pluggable providers behind one interface, chosen per room.

A provider turns one utterance (16 kHz mono PCM) into text. Profiles come from
the server config; a moderator picks the profile and model for their room in
the plugin's Settings tab. A profile may name a fallback profile, used when it
fails (never silently: every fallback is logged).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from ..config import Config, SttProfile
from ..langs import clean_transcript, foreign_script, norm_lang, script_lang

log = logging.getLogger("live_minutes.stt")


@dataclass
class SttResult:
    text: str
    lang: str
    engine: str


class Provider:
    """Interface every engine implements."""

    def __init__(self, profile: SttProfile):
        self.profile = profile

    async def transcribe(self, pcm: bytes, language: str, candidates: list[str], model: str) -> SttResult:
        raise NotImplementedError

    async def start(self) -> None:
        return None

    async def health(self) -> dict:
        return {"ok": True}

    async def close(self) -> None:
        return None


def make_provider(profile: SttProfile, http=None) -> Provider:
    if profile.type == "faster-whisper":
        from .faster_whisper import FasterWhisperProvider
        return FasterWhisperProvider(profile)
    if profile.type == "openai":
        from .openai_compat import OpenAICompatProvider
        return OpenAICompatProvider(profile, http=http)
    raise ValueError(f"unknown stt type {profile.type}")


class SttRouter:
    """Runs a room's chosen profile/model, falls back on failure, applies the language guard."""

    def __init__(self, cfg: Config, http=None, providers: dict[str, Provider] | None = None):
        self.cfg = cfg
        self.providers = providers if providers is not None else {
            pid: make_provider(p, http) for pid, p in cfg.profiles.items()}

    def resolve(self, profile_id: str, model: str) -> tuple[str, str]:
        pid = profile_id if profile_id in self.cfg.profiles else self.cfg.default_profile
        prof = self.cfg.profiles[pid]
        return pid, (model if model in prof.models else prof.default_model)

    async def transcribe(self, pcm: bytes, *, profile_id: str, model: str, language: str,
                         candidates: list[str], final: bool = True) -> SttResult:
        pid, model = self.resolve(profile_id, model)
        tried: list[str] = []
        last_err: Exception | None = None
        while pid and pid not in tried:
            tried.append(pid)
            prov = self.providers[pid]
            try:
                res = await prov.transcribe(pcm, language, candidates, model)
                return await self._guard(prov, pcm, res, language, candidates, model, final)
            except Exception as e:  # noqa: BLE001 - any engine failure moves to the fallback
                last_err = e
                nxt = self.cfg.profiles[pid].fallback
                if final:
                    log.warning("stt profile %s failed (%s)%s", pid, e,
                                f" - falling back to {nxt}" if nxt else " - no fallback configured")
                pid = nxt
                if pid:
                    model = self.cfg.profiles[pid].default_model
        raise RuntimeError(f"speech-to-text failed: {last_err}")

    async def _guard(self, prov, pcm, res, language, candidates, model, final) -> SttResult:
        text = clean_transcript(res.text)
        lang = norm_lang(res.lang) or language or script_lang(text, candidates)
        if text and candidates and foreign_script(text, candidates):
            if not final:
                return SttResult("", lang, res.engine)           # live line: just do not show it
            for redo in candidates[:2]:                          # re-run with the language fixed
                r2 = await prov.transcribe(pcm, redo, candidates, model)
                t2 = clean_transcript(r2.text)
                if t2 and not foreign_script(t2, candidates):
                    log.info("language guard: %r -> [%s] %r", text[:40], redo, t2[:60])
                    return SttResult(t2, redo, res.engine)
            log.info("language guard: dropped %r (not in %s)", text[:60], ",".join(candidates))
            return SttResult("", lang, res.engine)
        return SttResult(text, lang, res.engine)

    async def start(self):
        for p in self.providers.values():
            await p.start()

    async def health(self) -> dict:
        out = {}
        for pid, prov in self.providers.items():
            try:
                out[pid] = await prov.health()
            except Exception as e:  # noqa: BLE001
                out[pid] = {"ok": False, "error": str(e)[:200]}
        return out

    async def close(self):
        for p in self.providers.values():
            await p.close()
