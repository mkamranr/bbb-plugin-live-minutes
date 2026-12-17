"""Segmenter, language helpers, config validation, STT router, LLM JSON extraction."""
import asyncio

import pytest

from conftest import FakeStt, make_cfg, silence, tone
from live_minutes import config as cfgmod
from live_minutes.audio import Segmenter
from live_minutes.langs import clean_transcript, foreign_script, is_rtl_text, norm_lang
from live_minutes.llm import extract_json
from live_minutes.stt import SttRouter
from live_minutes.stt.openai_compat import parse_reply


# ---------------------------------------------------------------- segmenter
def feed_all(seg, pcm, step=3200):
    out = []
    for i in range(0, len(pcm), step):
        out += seg.feed(pcm[i:i + step])
    return out


def test_sentence_then_pause_is_one_final_with_preroll():
    seg = Segmenter(partials=False)
    ev = feed_all(seg, silence(400) + tone(1000) + silence(700))
    finals = [e for e in ev if e[0] == "final"]
    assert len(finals) == 1
    # 1000 ms of speech + the 500 ms pause that ended it + up to 300 ms of pre-roll
    assert 1500 * 32 <= len(finals[0][1]) <= 1800 * 32


def test_click_is_dropped_not_finalised():
    seg = Segmenter(partials=False)
    ev = feed_all(seg, silence(300) + tone(80) + silence(700))
    assert [e[0] for e in ev] == ["dropped"]


def test_long_speech_is_cut_at_max_length():
    seg = Segmenter(partials=False, max_utterance_ms=2000)
    ev = feed_all(seg, tone(5000))
    assert len([e for e in ev if e[0] == "final"]) == 2


def test_partials_while_talking():
    seg = Segmenter(partials=True, partial_every_ms=400, min_partial_ms=300)
    ev = feed_all(seg, tone(1500) + silence(600))
    kinds = [e[0] for e in ev]
    assert kinds.count("partial") >= 2 and kinds[-1] == "final"


def test_flush_hands_over_unfinished_sentence():
    seg = Segmenter(partials=False)
    feed_all(seg, tone(800))
    assert [e[0] for e in seg.flush()] == ["final"]
    assert seg.flush() == []


# ---------------------------------------------------------------- languages
def test_norm_lang():
    assert norm_lang("en-US") == "en" and norm_lang("Arabic") == "ar" and norm_lang("xx") == ""


def test_hallucinations_and_sound_tags_removed():
    assert clean_transcript(" Thank you. ") == ""
    assert clean_transcript("(applause)") == ""
    assert clean_transcript("اشترك في القناة") == ""
    assert clean_transcript("Thank you for the report on the vendors") != ""


def test_dominant_script_direction():
    assert is_rtl_text("Microsoft تعمل على نظام جديد للمستشفى")      # Arabic line starting with a Latin word
    assert not is_rtl_text("The meeting with محمد went well")


def test_foreign_script_guard():
    assert foreign_script("यह एक परीक्षण है", ["ar", "en"])
    assert not foreign_script("مرحبا Hello", ["ar", "en"])


# ---------------------------------------------------------------- config
def test_proxy_mode_requires_a_real_key():
    with pytest.raises(ValueError, match="proxy_key"):
        cfgmod.load(data={"auth": {"mode": "proxy", "proxy_key": "short"},
                          "stt": {"profiles": [{"id": "a", "type": "openai", "base_url": "x", "models": ["m"]}]}})


def test_env_expansion(monkeypatch):
    monkeypatch.setenv("LM_TEST_KEY", "x" * 30)
    c = cfgmod.load(data={"auth": {"proxy_key": "${LM_TEST_KEY}"},
                          "llm": {"model": "${LM_UNSET:-fallback-model}"},
                          "stt": {"profiles": [{"id": "a", "type": "openai", "base_url": "x", "models": ["m"]}]}})
    assert c["auth"]["proxy_key"] == "x" * 30 and c["llm"]["model"] == "fallback-model"


def test_profile_validation():
    with pytest.raises(ValueError, match="default_model"):
        make_cfg(stt={"profiles": [{"id": "a", "type": "openai", "base_url": "x", "models": ["m"],
                                    "default_model": "zz"}]})
    with pytest.raises(ValueError, match="unknown profile"):
        make_cfg(stt={"profiles": [{"id": "a", "type": "openai", "base_url": "x", "models": ["m"],
                                    "fallback": "nope"}]})


def test_trusted_peers_cidr():
    c = make_cfg(auth={"trusted_peers": ["172.16.0.0/12", "::1"]})
    assert c.peer_trusted("172.17.0.1") and c.peer_trusted("::1")
    assert not c.peer_trusted("8.8.8.8") and not c.peer_trusted("not-an-ip")


# ---------------------------------------------------------------- STT router
def router(cfg, main_fail=False):
    p = {"main": FakeStt(cfg.profiles["main"], fail=main_fail), "backup": FakeStt(cfg.profiles["backup"])}
    return SttRouter(cfg, providers=p), p


def run(coro):
    return asyncio.run(coro)


def test_router_falls_back_and_uses_fallback_default_model(cfg):
    r, p = router(cfg, main_fail=True)
    res = run(r.transcribe(b"\0" * 100, profile_id="main", model="m2", language="", candidates=["en"]))
    assert res.text and p["backup"].calls[0]["model"] == "b1"


def test_router_unknown_model_uses_profile_default(cfg):
    r, p = router(cfg)
    run(r.transcribe(b"\0" * 100, profile_id="main", model="zzz", language="", candidates=["en"]))
    assert p["main"].calls[0]["model"] == "m1"


def test_router_language_guard_retranscribes(cfg):
    r, p = router(cfg)
    p["main"].answers = [("यह एक परीक्षण है", "hi"), ("مرحبا بالجميع", "ar")]
    res = run(r.transcribe(b"\0" * 100, profile_id="main", model="m1", language="", candidates=["ar", "en"]))
    assert res.text == "مرحبا بالجميع" and res.lang == "ar"
    assert p["main"].calls[1]["language"] == "ar"


def test_router_guard_hides_foreign_partial(cfg):
    r, p = router(cfg)
    p["main"].answers = [("यह एक परीक्षण है", "hi")]
    res = run(r.transcribe(b"\0", profile_id="main", model="m1", language="", candidates=["en"], final=False))
    assert res.text == "" and len(p["main"].calls) == 1


def test_router_raises_when_everything_fails():
    cfg = make_cfg()
    p = {"main": FakeStt(cfg.profiles["main"], fail=True), "backup": FakeStt(cfg.profiles["backup"], fail=True)}
    with pytest.raises(RuntimeError, match="speech-to-text failed"):
        run(SttRouter(cfg, providers=p).transcribe(b"\0", profile_id="main", model="m1", language="",
                                                   candidates=[]))


def test_parse_reply_shapes():
    assert parse_reply({"text": " hi ", "language": "English"}) == ("hi", "english")
    assert parse_reply({"segments": [{"text": "a"}, {"text": "b"}]})[0] == "a b"
    assert parse_reply({"result": {"text": "x"}})[0] == "x"
    assert parse_reply("plain")[0] == "plain"


def test_extract_json_tolerates_fences_and_trailing_commas():
    assert extract_json('```json\n{"a": [1, 2,],}\n```') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        extract_json("no json here")
