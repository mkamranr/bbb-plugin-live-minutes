"""OpenAI-compatible chat completions (OpenAI, vLLM, Ollama, LM Studio, llama.cpp server, ...)."""
from __future__ import annotations

import json
import re

import httpx

_THINK = re.compile(r"<think>.*?</think>", re.S)


class LlmError(RuntimeError):
    pass


class Llm:
    def __init__(self, cfg: dict, http_async: httpx.AsyncClient | None = None,
                 http_sync: httpx.Client | None = None):
        self.base_url = str(cfg.get("base_url") or "").rstrip("/")
        self.api_key = str(cfg.get("api_key") or "")
        self.model = str(cfg.get("model") or "")
        self.temperature = float(cfg.get("temperature", 0.2))
        self.timeout = float(cfg.get("timeout") or 600)
        self.extra = dict(cfg.get("extra_body") or {})
        self._async = http_async
        self._sync = http_sync

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model)

    def _body(self, system: str, user: str, max_tokens: int, temperature: float | None) -> dict:
        return {"model": self.model, "max_tokens": max_tokens,
                "temperature": self.temperature if temperature is None else temperature,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                **self.extra}

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    @staticmethod
    def _content(r: httpx.Response) -> str:
        if r.status_code >= 400:
            raise LlmError(f"LLM HTTP {r.status_code}: {r.text[:300]}")
        try:
            out = r.json()["choices"][0]["message"].get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise LlmError(f"LLM reply has no message content: {r.text[:300]}") from e
        return _THINK.sub("", out).strip()

    async def achat(self, system: str, user: str, max_tokens: int = 600, temperature: float | None = None,
                    timeout: float | None = None) -> str:
        if not self.configured:
            raise LlmError("no LLM is configured (llm.base_url / llm.model)")
        http = self._async or httpx.AsyncClient()
        r = await http.post(self.base_url + "/chat/completions", headers=self._headers(),
                            json=self._body(system, user, max_tokens, temperature),
                            timeout=timeout or self.timeout)
        return self._content(r)

    def chat(self, system: str, user: str, max_tokens: int = 4000, temperature: float | None = None) -> str:
        if not self.configured:
            raise LlmError("no LLM is configured (llm.base_url / llm.model)")
        http = self._sync or httpx.Client()
        r = http.post(self.base_url + "/chat/completions", headers=self._headers(),
                      json=self._body(system, user, max_tokens, temperature), timeout=self.timeout)
        return self._content(r)


def extract_json(text: str):
    """The JSON object in a model reply (tolerates code fences, prose around it, trailing commas)."""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("no JSON object in the reply")
    t = t[i:j + 1]
    try:
        return json.loads(t)
    except ValueError:
        return json.loads(re.sub(r",\s*([}\]])", r"\1", t))
