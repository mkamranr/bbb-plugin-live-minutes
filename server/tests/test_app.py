"""The server end to end: auth, websocket subtitles, transcript, room settings, minutes, meeting end."""
import hashlib
import time
import urllib.parse

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from conftest import FakeLlm, FakeStt, make_cfg, proxy_headers, silence, tone
from live_minutes.app import create_app
from live_minutes.store import Store
from live_minutes.stt import SttRouter

SECRET = "s3cr3t-bbb"


def build(cfg=None, bbb_handler=None):
    cfg = cfg or make_cfg()
    providers = {"main": FakeStt(cfg.profiles["main"]), "backup": FakeStt(cfg.profiles["backup"])}
    store = Store(":memory:")
    llm = FakeLlm()
    http = httpx.AsyncClient(transport=httpx.MockTransport(bbb_handler)) if bbb_handler else None
    app = create_app(cfg, store=store, stt=SttRouter(cfg, providers=providers), llm=llm, bbb_http=http,
                     background=False)
    return app, store, providers, llm


@pytest.fixture
def env():
    app, store, providers, llm = build()
    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        yield client, store, providers, llm


def until(ws, kind, limit=20, where=lambda m: True):
    for _ in range(limit):
        m = ws.receive_json()
        if m.get("type") == kind and where(m):
            return m
    raise AssertionError(f"no {kind} message")


def wait_minutes(client, mid, headers, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        m = client.get(f"/api/minutes/{mid}", headers=headers).json()
        if m["status"] in ("done", "error", "skipped"):
            return m
        time.sleep(0.05)
    raise AssertionError("minutes never finished")


# ---------------------------------------------------------------- auth
def test_health_is_public(env):
    client, *_ = env
    h = client.get("/health").json()
    assert h["service"] == "live-minutes" and h["ok"] is True
    # reachable by anyone through nginx: must not describe meetings or people
    assert not {"rooms", "people", "meetings", "users"} & set(h)


@pytest.mark.parametrize("change", [{"x-lm-proxy-key": "wrong" * 8}, {"x-lm-proxy-key": ""},
                                    {"x-bbb-user-id": ""}, {"x-bbb-user-online": "false"}])
def test_bad_proxy_identity_is_refused(env, change):
    client, *_ = env
    h = proxy_headers()
    h.update(change)
    r = client.get("/api/session", headers=h)
    assert r.status_code == 403 and "verified participant" in r.json()["error"]


def test_untrusted_peer_is_refused():
    app, *_ = build()
    with TestClient(app, client=("10.9.9.9", 50000)) as client:
        assert client.get("/api/session", headers=proxy_headers()).status_code == 403


def test_session_decodes_names_and_hides_settings_from_viewers(env):
    client, *_ = env
    mod = client.get("/api/session", headers=proxy_headers()).json()
    assert mod["meeting"]["name"] == "Weekly sync" and mod["settings"]["minutes_languages"] == ["en", "ar"]
    viewer = client.get("/api/session", headers=proxy_headers(user="u2", moderator=False)).json()
    assert viewer["settings"] is None and viewer["profiles"] is None and viewer["canReadMinutes"] is False


def test_cross_origin_write_is_refused(env):
    client, *_ = env
    r = client.post("/api/room/capture", json={"on": True}, headers=proxy_headers(origin="https://evil.example"))
    assert r.status_code == 403


def test_websocket_needs_same_origin(env):
    client, *_ = env
    h = proxy_headers()
    h.pop("origin")
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws", headers=h) as ws:
            ws.receive_json()
    assert e.value.code == 4403


def test_websocket_without_identity_is_refused(env):
    client, *_ = env
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws", headers=proxy_headers(key="x" * 32)) as ws:
            ws.receive_json()
    assert e.value.code == 4401


# ---------------------------------------------------------------- settings
def test_only_moderators_change_settings(env):
    client, *_ = env
    r = client.put("/api/room/settings", json={"auto_start": True}, headers=proxy_headers(moderator=False))
    assert r.status_code == 403
    assert client.post("/api/room/capture", json={"on": True},
                       headers=proxy_headers(moderator=False)).status_code == 403


@pytest.mark.parametrize("body,msg", [({"nope": 1}, "unknown setting"), ({"stt_profile": "x"}, "unknown"),
                                      ({"stt_model": "b1"}, "not offered"),
                                      ({"translation_languages": ["en", "zz"]}, "supported language"),
                                      ({"translation_languages": ["en", "fr", "de", "es", "it", "ru"]}, "at most")])
def test_settings_are_validated(env, body, msg):
    client, *_ = env
    r = client.put("/api/room/settings", json=body, headers=proxy_headers())
    assert r.status_code == 400 and msg in r.json()["error"]


def test_settings_persist_per_room_across_sessions(env):
    client, *_ = env
    r = client.put("/api/room/settings", json={"stt_profile": "backup", "spoken_languages": ["ar", "en"],
                                               "share_minutes_with_viewers": True}, headers=proxy_headers())
    assert r.status_code == 200 and r.json()["settings"]["stt_model"] == "b1"     # model follows the profile
    later = client.get("/api/session", headers=proxy_headers(meeting="int-2")).json()   # next session, same room
    assert later["settings"]["stt_profile"] == "backup" and later["settings"]["spoken_languages"] == ["ar", "en"]
    other = client.get("/api/session", headers=proxy_headers(meeting="int-3", ext="room-9")).json()
    assert other["settings"]["stt_profile"] == "main"


# ---------------------------------------------------------------- live flow
def speak(ws):
    ws.send_json({"type": "mic", "on": True})
    ws.send_bytes(silence(300) + tone(1000) + silence(700))


def test_speech_becomes_caption_translation_and_transcript(env):
    client, store, providers, llm = env
    with client.websocket_connect("/ws", headers=proxy_headers()) as mod, \
            client.websocket_connect("/ws", headers=proxy_headers(user="u2", name="Bob", moderator=False)) as bob:
        assert until(mod, "ready")["moderator"] is True
        assert until(bob, "ready")["moderator"] is False
        speak(bob)                                       # not capturing yet: audio is ignored
        assert client.post("/api/room/capture", json={"on": True}, headers=proxy_headers()).status_code == 200
        until(bob, "state", where=lambda m: m["capturing"] is True)
        bob.send_json({"type": "prefs", "lang": "ar", "speak": "en"})
        speak(bob)
        cap = until(mod, "caption")
        assert cap["speaker"] == "Bob" and cap["text"].startswith("Hello everyone") and cap["lang"] == "en"
        tr = until(mod, "caption_tr")
        assert tr["id"] == cap["id"] and tr["tr"]["ar"].startswith("<ar>")
        assert until(bob, "caption")["id"] == cap["id"]
    calls = providers["main"].calls
    assert len(calls) == 1 and calls[0]["language"] == "en"      # the speaker's fixed language is used
    items = client.get("/api/transcript", headers=proxy_headers()).json()["items"]
    assert len(items) == 1 and items[0]["speaker"] == "Bob" and items[0]["tr"]["ar"].startswith("<ar>")
    txt = client.get("/api/transcript/download?format=txt", headers=proxy_headers()).text
    assert "Bob: Hello everyone" in txt


def test_muted_participant_audio_is_ignored(env):
    client, store, providers, _ = env
    client.post("/api/room/capture", json={"on": True}, headers=proxy_headers())
    with client.websocket_connect("/ws", headers=proxy_headers()) as ws:
        until(ws, "ready")
        ws.send_bytes(tone(1000) + silence(700))               # no {"type":"mic","on":true}
        ws.send_json({"type": "ping"})
        until(ws, "pong")
    assert providers["main"].calls == []


def test_test_caption_goes_only_to_the_requester_and_is_not_stored(env):
    client, store, *_ = env
    with client.websocket_connect("/ws", headers=proxy_headers()) as ws:
        until(ws, "ready")
        ws.send_json({"type": "test"})
        cap = until(ws, "caption")
        assert cap["test"] is True
    assert client.get("/api/transcript", headers=proxy_headers()).json()["items"] == []


# ---------------------------------------------------------------- minutes
def seed(store, n=5, meeting="int-1", ext="room-1"):
    store.touch_meeting(meeting, ext, "Weekly sync", "u1", "Alice", True)
    for i in range(n):
        store.add_utterance(meeting, time.time() + i, "u1", "Alice", "en", f"We discussed item {i}.")


def test_draft_minutes_permissions_and_downloads(env):
    client, store, *_ = env
    h = proxy_headers()
    assert client.post("/api/minutes", headers=h).status_code == 409          # nothing transcribed yet
    seed(store)
    assert client.post("/api/minutes", headers=proxy_headers(moderator=False)).status_code == 403
    mid = client.post("/api/minutes", headers=h).json()["id"]
    m = wait_minutes(client, mid, h)
    assert m["status"] == "done" and m["kind"] == "draft" and set(m["data"]["minutes"]) == {"en", "ar"}
    md = client.get(f"/api/minutes/{mid}/download?format=md&lang=ar", headers=h)
    assert md.status_code == 200 and "مراجعة الميزانية" in md.text
    docx = client.get(f"/api/minutes/{mid}/download?format=docx", headers=h)
    assert docx.content[:2] == b"PK" and "attachment" in docx.headers["content-disposition"]
    pdf = client.get(f"/api/minutes/{mid}/download?format=pdf", headers=h)
    assert pdf.status_code in (200, 501)
    if pdf.status_code == 501:
        assert "WeasyPrint" in pdf.json()["error"]
    # viewers: hidden unless the room shares minutes
    v = proxy_headers(user="u2", moderator=False)
    assert client.get("/api/minutes", headers=v).json() == {"items": [], "canRead": False}
    assert client.get(f"/api/minutes/{mid}", headers=v).status_code == 403
    client.put("/api/room/settings", json={"share_minutes_with_viewers": True}, headers=h)
    assert client.get(f"/api/minutes/{mid}", headers=v).status_code == 200
    # another room never sees them
    assert client.get(f"/api/minutes/{mid}", headers=proxy_headers(meeting="x", ext="room-2")).status_code == 404


def test_previous_sessions_are_listed_for_the_same_room(env):
    client, store, *_ = env
    seed(store, meeting="old-session")
    old = client.post("/api/minutes", headers=proxy_headers(meeting="old-session")).json()["id"]
    wait_minutes(client, old, proxy_headers(meeting="old-session"))
    items = client.get("/api/minutes", headers=proxy_headers(meeting="new-session")).json()["items"]
    assert [i["id"] for i in items] == [old] and items[0]["current"] is False


def test_meeting_end_by_idle_writes_final_minutes_or_skips_short_ones():
    cfg = make_cfg(rooms={"idle_end_minutes": 1})
    app, store, _, _ = build(cfg)
    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        seed(store, n=5)
        seed(store, n=1, meeting="int-short", ext="room-short")
        hub = app.state.hub
        client.portal.call(hub._watch_once, time.time() + 120)
        assert store.meeting("int-1")["ended"] and store.meeting("int-short")["ended"]
        short = store.minutes_for_room("room-short")
        assert short[0]["status"] == "skipped" and "only 1 transcript line" in short[0]["error"]
        final = store.minutes_for_room("room-1")[0]
        m = wait_minutes(client, final["id"], proxy_headers(meeting="int-next"))
        assert m["status"] == "done" and m["kind"] == "final"


def test_meeting_end_via_signed_bbb_api_after_grace():
    seen = []

    def handler(req: httpx.Request):
        q = req.url.query.decode()
        params, checksum = q.rsplit("&checksum=", 1)
        assert hashlib.sha256(("getMeetingInfo" + params + SECRET).encode()).hexdigest() == checksum
        seen.append(urllib.parse.parse_qs(params)["meetingID"][0])
        return httpx.Response(200, text="<response><returncode>FAILED</returncode>"
                                         "<messageKey>notFound</messageKey></response>")

    cfg = make_cfg(bbb={"url": "https://bbb.example.org/bigbluebutton/", "secret": SECRET,
                        "end_grace_seconds": 60})
    app, store, _, _ = build(cfg, bbb_handler=handler)
    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        seed(store, n=5)
        hub = app.state.hub
        now = time.time()
        client.portal.call(hub._watch_once, now)
        assert not store.meeting("int-1")["ended"]                 # first sighting: grace period
        client.portal.call(hub._watch_once, now + 61)
        assert store.meeting("int-1")["ended"] and seen == ["room-1", "room-1"]


def test_bbb_api_trouble_never_ends_a_meeting():
    cfg = make_cfg(bbb={"url": "https://bbb.example.org/bigbluebutton/", "secret": SECRET})
    app, store, _, _ = build(cfg, bbb_handler=lambda req: httpx.Response(500, text="boom"))
    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        seed(store, n=5)
        for k in range(3):
            client.portal.call(app.state.hub._watch_once, time.time() + k * 3600)
        assert not store.meeting("int-1")["ended"]
