"""Subtitle translation: one LLM call per finished sentence, into every language the room asked for."""
from __future__ import annotations

import json
import logging

from .langs import LANG_NAMES
from .llm import Llm, extract_json

log = logging.getLogger("live_minutes.translate")

SYSTEM = ("You are a professional simultaneous interpreter in a live meeting. Translate the speaker's sentence "
          "into every requested language. Keep names, numbers and technical terms accurate; keep the register "
          "natural and short. Reply with ONLY a JSON object: keys are the language codes given, values are the "
          "translations. No explanations.")


class Translator:
    def __init__(self, llm: Llm, cfg: dict):
        self.llm = llm
        self.enabled = bool(cfg.get("enabled", True)) and llm.configured
        self.timeout = float(cfg.get("timeout") or 20)
        self.max_languages = int(cfg.get("max_languages") or 5)
        self.glossary = [ln.strip() for ln in str(cfg.get("glossary") or "").splitlines() if "=" in ln][:80]

    async def translate(self, text: str, src: str, targets: list[str]) -> dict[str, str]:
        """{lang: text}. An empty dict when there is nothing to do; raises on LLM failure."""
        want = [t for t in targets if t in LANG_NAMES and t != src][: self.max_languages]
        if not (self.enabled and text and want):
            return {}
        system = SYSTEM
        if self.glossary:
            system += "\nAlways use this glossary (term = preferred translation):\n" + "\n".join(self.glossary)
        user = json.dumps({"source_language": LANG_NAMES.get(src, "auto-detect"),
                           "translate_to": {t: LANG_NAMES[t] for t in want}, "sentence": text},
                          ensure_ascii=False)
        out = await self.llm.achat(system, user, max_tokens=200 + 120 * len(want), temperature=0,
                                   timeout=self.timeout)
        try:
            data = extract_json(out)
        except ValueError:
            log.warning("translation reply was not JSON: %r", out[:200])
            return {}
        return {k: str(v).strip() for k, v in data.items() if k in want and str(v).strip()}
