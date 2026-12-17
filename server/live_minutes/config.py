"""Configuration: one YAML file (LM_CONFIG, default /etc/live-minutes/config.yaml).

Any string value may reference an environment variable as ${NAME} or
${NAME:-default}, so secrets can live in the environment instead of the file.
Missing keys fall back to DEFAULTS. Unknown keys are ignored with a warning.
"""
from __future__ import annotations

import copy
import ipaddress
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger("live_minutes.config")

DEFAULTS: dict[str, Any] = {
    "server": {
        "data_dir": "/data",
        "timezone": "UTC",
        "retention_days": 90,          # 0 = keep forever
        "log_level": "INFO",
    },
    "auth": {
        "mode": "proxy",               # proxy | dev  (dev trusts query parameters: local testing ONLY)
        "proxy_key": "",
        "trusted_peers": ["127.0.0.1/32", "::1/128", "172.16.0.0/12"],
        "allowed_origins": [],         # empty = the Origin must match the Host the request came to
    },
    "bbb": {
        "url": "",                     # https://bbb.example.com/bigbluebutton/  (empty = no BBB API calls)
        "secret": "",
        "checksum": "sha256",          # sha1 | sha256 | sha384 | sha512 - must be enabled in bbb-web
        "verify_tls": True,
        "ca_file": "",
        "poll_seconds": 15,
        "end_grace_seconds": 60,
    },
    "stt": {
        "default_profile": "",
        "profiles": [],
        "segmenter": {
            "silence_end_ms": 500,
            "max_utterance_ms": 12000,
            "preroll_ms": 300,
            "min_voiced_ms": 100,
            "min_partial_ms": 500,
            "partials": True,
            "partial_every_ms": 800,
        },
    },
    "llm": {
        "base_url": "",
        "api_key": "",
        "model": "",
        "temperature": 0.2,
        "timeout": 600,
        "extra_body": {},
    },
    "translation": {
        "enabled": True,
        "timeout": 20,
        "max_languages": 5,
        "glossary": "",
    },
    "minutes": {
        "enabled": True,
        "min_utterances": 3,
        "insights": True,
        "max_tokens": 8000,
        "chunk_chars": 60000,
    },
    "rooms": {
        "transcription": "off",        # off = a moderator switches it on; on = starts with the meeting
        "spoken_languages": [],
        "translation_languages": [],
        "minutes_languages": ["en"],
        "auto_minutes": True,
        "allow_viewer_minutes": False,
        "idle_end_minutes": 10,        # no BBB API configured: a room with nobody connected this long has ended
    },
}

_ENV = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def _expand(v: Any) -> Any:
    if isinstance(v, str):
        return _ENV.sub(lambda m: os.environ.get(m.group(1), m.group(2) or ""), v)
    if isinstance(v, list):
        return [_expand(x) for x in v]
    if isinstance(v, dict):
        return {k: _expand(x) for k, x in v.items()}
    return v


def _merge(base: dict, over: dict, path: str = "") -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if k not in base:
            if path:                    # top-level unknown sections are tolerated silently
                log.warning("config: unknown key %s%s ignored", path, k)
            continue
        if isinstance(base[k], dict) and isinstance(v, dict) and k not in ("extra_body",):
            out[k] = _merge(base[k], v, f"{path}{k}.")
        else:
            out[k] = v
    return out


@dataclass
class SttProfile:
    id: str
    type: str                          # faster-whisper | openai
    label: str = ""
    models: list[str] = field(default_factory=list)
    default_model: str = ""
    options: dict[str, Any] = field(default_factory=dict)
    fallback: str = ""

    def public(self) -> dict:
        return {"id": self.id, "label": self.label or self.id, "type": self.type,
                "models": self.models, "default_model": self.default_model}


@dataclass
class Config:
    raw: dict[str, Any]
    profiles: dict[str, SttProfile]

    def __getitem__(self, k: str) -> Any:
        return self.raw[k]

    @property
    def default_profile(self) -> str:
        want = self.raw["stt"]["default_profile"]
        if want in self.profiles:
            return want
        return next(iter(self.profiles), "")

    def peer_trusted(self, host: str) -> bool:
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return False
        for net in self.raw["auth"]["trusted_peers"]:
            try:
                if ip in ipaddress.ip_network(str(net), strict=False):
                    return True
            except ValueError:
                log.warning("config: trusted_peers entry %r is not an address or network", net)
        return False


def _profiles(stt: dict) -> dict[str, SttProfile]:
    out: dict[str, SttProfile] = {}
    for p in stt.get("profiles") or []:
        if not isinstance(p, dict) or not p.get("id") or p.get("type") not in ("faster-whisper", "openai"):
            raise ValueError(f"config: stt profile needs an id and type faster-whisper|openai: {p!r}")
        models = [str(m) for m in (p.get("models") or []) if m]
        if not models:
            raise ValueError(f"config: stt profile {p['id']} lists no models")
        default = str(p.get("default_model") or models[0])
        if default not in models:
            raise ValueError(f"config: stt profile {p['id']}: default_model {default} is not in models")
        opts = {k: v for k, v in p.items() if k not in ("id", "type", "label", "models", "default_model", "fallback")}
        out[p["id"]] = SttProfile(id=str(p["id"]), type=p["type"], label=str(p.get("label") or ""),
                                  models=models, default_model=default, options=opts,
                                  fallback=str(p.get("fallback") or ""))
    for p in out.values():
        if p.fallback and p.fallback not in out:
            raise ValueError(f"config: stt profile {p.id} falls back to unknown profile {p.fallback}")
    return out


def load(path: str | None = None, data: dict | None = None) -> Config:
    """Load from a dict (tests) or a YAML file."""
    if data is None:
        path = path or os.environ.get("LM_CONFIG", "/etc/live-minutes/config.yaml")
        import yaml
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    raw = _merge(DEFAULTS, _expand(data))
    if raw["auth"]["mode"] not in ("proxy", "dev"):
        raise ValueError("config: auth.mode must be proxy or dev")
    if raw["auth"]["mode"] == "proxy" and len(str(raw["auth"]["proxy_key"])) < 24:
        raise ValueError("config: auth.proxy_key must be set (24+ characters) in proxy mode")
    if raw["bbb"]["checksum"] not in ("sha1", "sha256", "sha384", "sha512"):
        raise ValueError("config: bbb.checksum must be sha1, sha256, sha384 or sha512")
    profiles = _profiles(raw["stt"])
    if not profiles:
        raise ValueError("config: define at least one stt profile")
    return Config(raw=raw, profiles=profiles)
