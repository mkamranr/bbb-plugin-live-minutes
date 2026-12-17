"""The shipped deployment files agree with the code that reads them."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from live_minutes import app as appmod
from live_minutes import config

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy"


def _example(monkeypatch) -> config.Config:
    monkeypatch.setenv("LM_PROXY_KEY", "x" * 32)
    data = yaml.safe_load((DEPLOY / "config.example.yaml").read_text(encoding="utf-8"))
    return config.load(data=data)


def test_example_config_loads_and_uses_only_known_keys(monkeypatch, caplog):
    cfg = _example(monkeypatch)
    assert "unknown key" not in caplog.text
    assert cfg.default_profile == "whisper-local"
    assert cfg["bbb"]["url"] == "" and cfg["llm"]["model"]          # env defaults expand
    assert appmod.default_settings(cfg)["auto_start"] is False


def test_example_config_has_no_literal_secrets():
    text = (DEPLOY / "config.example.yaml").read_text(encoding="utf-8")
    for key in ("proxy_key", "secret", "api_key"):
        for m in re.finditer(rf"^\s*#?\s*{key}:\s*(\S+)", text, re.M):
            assert m.group(1).startswith("${"), f"{key} must come from the environment, got {m.group(1)}"


@pytest.mark.parametrize("value", ["on", True, "yes"])
def test_transcription_on_in_any_yaml_spelling(value):
    from conftest import make_cfg
    cfg = make_cfg(rooms={"transcription": value})
    assert appmod.default_settings(cfg)["auto_start"] is True


def test_nginx_template_forwards_every_header_the_server_reads():
    tpl = (DEPLOY / "nginx" / "live-minutes.nginx.tpl").read_text(encoding="utf-8")
    src = (ROOT / "server" / "live_minutes" / "app.py").read_text(encoding="utf-8")
    read = set(re.findall(r'"(x-bbb-[a-z-]+)"', src)) | {"x-lm-proxy-key"}
    sent = {h.lower() for h in re.findall(r"proxy_set_header\s+(X-(?:BBB|LM)-[A-Za-z-]+)", tpl)}
    assert read and read <= sent, f"nginx does not send {read - sent}"
    # the auth sub-request must never be an OPTIONS (bbb-web passes preflights unauthenticated)
    assert re.search(r"X-Original-Method\s+GET;", tpl)
    # the browser's cookies (BigBlueButton session) never reach the Live Minutes server
    assert re.search(r'proxy_set_header\s+Cookie\s+"";', tpl)
    assert tpl.count("__BACKEND__") >= 2 and "__KEY__" in tpl


def test_shell_and_template_files_are_lf_ascii():
    for p in [DEPLOY / "install-bbb.sh", DEPLOY / "nginx" / "live-minutes.nginx.tpl"]:
        data = p.read_bytes()
        assert b"\r\n" not in data, f"{p.name} has CRLF line endings (bash/nginx on Linux)"
        assert max(data) < 128, f"{p.name} is not ASCII"
