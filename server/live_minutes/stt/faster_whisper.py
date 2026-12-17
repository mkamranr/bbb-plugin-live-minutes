"""Built-in engine: faster-whisper running inside this server (CPU or GPU, fully offline).

Models load lazily on first use (or at start-up when `preload: true`) and stay
loaded; at most `max_loaded` models are kept. Inference is serialised per
model: one GPU/CPU pass at a time keeps latency predictable.

Profile options: device (auto|cpu|cuda), compute_type (default|int8|float16|...),
download_root (where models are cached), preload (bool), max_loaded (int),
beam_size (int).
"""
from __future__ import annotations

import asyncio
import collections
import logging
import time

from ..audio import pcm_to_float
from ..langs import LANG_NAMES
from . import Provider, SttResult

log = logging.getLogger("live_minutes.stt.whisper")


class FasterWhisperProvider(Provider):
    def __init__(self, profile):
        super().__init__(profile)
        o = profile.options
        self.device = str(o.get("device") or "auto")
        self.compute_type = str(o.get("compute_type") or "default")
        self.download_root = o.get("download_root") or None
        self.max_loaded = max(1, int(o.get("max_loaded") or 1))
        self.beam_size = max(1, int(o.get("beam_size") or 1))
        self.models: "collections.OrderedDict[str, object]" = collections.OrderedDict()
        self.locks: dict[str, asyncio.Lock] = {}
        self.load_lock = asyncio.Lock()
        self.errors: dict[str, str] = {}
        self.preload = bool(o.get("preload"))
        self._preload_task = None

    async def start(self):
        if self.preload:
            async def _warm():
                try:
                    await self._get(self.profile.default_model)
                except Exception as e:  # noqa: BLE001 - reported by health(), retried on first use
                    log.error("whisper preload failed: %s", e)
            self._preload_task = asyncio.create_task(_warm())

    def _load(self, name: str):
        from faster_whisper import WhisperModel
        t = time.time()
        m = WhisperModel(name, device=self.device, compute_type=self.compute_type,
                         download_root=self.download_root)
        log.info("whisper model %s loaded (%s/%s) in %.1fs", name, self.device, self.compute_type, time.time() - t)
        return m

    async def _get(self, name: str):
        if name in self.models:
            self.models.move_to_end(name)
            return self.models[name]
        async with self.load_lock:
            if name not in self.models:
                try:
                    self.models[name] = await asyncio.get_running_loop().run_in_executor(None, self._load, name)
                    self.errors.pop(name, None)
                except Exception as e:
                    self.errors[name] = str(e)[:300]
                    raise RuntimeError(f"whisper model {name} could not be loaded: {e}") from e
                self.locks.setdefault(name, asyncio.Lock())
                while len(self.models) > self.max_loaded:
                    old, _ = self.models.popitem(last=False)
                    log.info("whisper model %s unloaded (max_loaded=%d)", old, self.max_loaded)
        return self.models[name]

    def _run(self, model, audio, language, candidates):
        lang = language or None
        if not lang and candidates:
            try:                                    # most likely of the room's languages
                _, _, probs = model.detect_language(audio)
                allowed = [(p, code) for code, p in probs if code in candidates]
                if allowed:
                    lang = max(allowed)[1]
            except Exception:                       # older faster-whisper: let it detect
                lang = None
        segs, info = model.transcribe(audio, language=lang, beam_size=self.beam_size, temperature=0.0,
                                      condition_on_previous_text=False, without_timestamps=True,
                                      vad_filter=False)
        parts = [s.text.strip() for s in segs
                 if getattr(s, "no_speech_prob", 0.0) < 0.6
                 and getattr(s, "avg_logprob", 0.0) > -1.0
                 and getattr(s, "compression_ratio", 1.0) < 2.4]
        return " ".join(p for p in parts if p).strip(), (lang or getattr(info, "language", "") or "")

    async def transcribe(self, pcm, language, candidates, model):
        m = await self._get(model)
        audio = pcm_to_float(pcm)
        cands = [c for c in (candidates or []) if c in LANG_NAMES]
        async with self.locks[model]:
            text, lang = await asyncio.get_running_loop().run_in_executor(
                None, self._run, m, audio, language, cands)
        return SttResult(text, lang, f"whisper:{model}")

    async def health(self):
        try:
            import faster_whisper  # noqa: F401
        except Exception as e:      # noqa: BLE001
            return {"ok": False, "error": f"faster-whisper is not installed: {e}"}
        return {"ok": not self.errors, "loaded": list(self.models), "errors": self.errors,
                "device": self.device}
