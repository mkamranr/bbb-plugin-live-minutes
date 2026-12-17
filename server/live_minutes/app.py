"""HTTP + WebSocket server.

Everything under /ws and /api is reached ONLY through BigBlueButton's nginx,
which first asks bbb-web whether the caller's session token belongs to a live
participant (auth_request -> /bigbluebutton/connection/checkGraphqlAuthorization)
and then forwards the verified identity in X-BBB-* headers together with a
shared proxy key. The server trusts those headers only with the right key and
only from a trusted peer address.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import time
import urllib.parse
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response

from . import __version__
from .audio import RATE, Segmenter
from .bbb import BbbApi, tls_verify
from .config import Config
from .langs import LANG_NAMES, clean_lang_list, norm_lang
from .llm import Llm
from .minutes import render
from .minutes.generate import generate
from .store import Store
from .stt import SttRouter
from .translate import Translator

log = logging.getLogger("live_minutes")

MAX_AUDIO_FRAME = 64 * 1024          # bytes per websocket message (100 ms of audio is 3200)
MAX_QUEUED = 200                     # per speaker; beyond this the server is far too slow - say so
TEST_TEXT = "This is a test subtitle from Live Minutes."


# ============================================================== identity
@dataclass
class Identity:
    user_id: str
    user_name: str
    meeting_id: str
    ext_id: str
    meeting_name: str
    moderator: bool


def _hdr(h, name: str) -> str:
    return urllib.parse.unquote_plus(h.get(name, "") or "").strip()


def identify(cfg: Config, headers, peer: str, query) -> Identity | None:
    a = cfg["auth"]
    if a["mode"] == "dev":
        user = query.get("user", "")
        if not user:
            return None
        meeting = query.get("meeting", "dev-meeting")
        return Identity(user, query.get("name", user), meeting, query.get("ext", meeting),
                        query.get("meetingName", "Dev meeting"), query.get("mod", "") in ("1", "true"))
    key = headers.get("x-lm-proxy-key", "")
    if not (key and hmac.compare_digest(key.encode(), str(a["proxy_key"]).encode())):
        return None
    if not cfg.peer_trusted(peer):
        log.warning("refused: proxy headers from untrusted peer %s (auth.trusted_peers)", peer)
        return None
    user_id, meeting_id = _hdr(headers, "x-bbb-user-id"), _hdr(headers, "x-bbb-meeting-id")
    if not user_id or not meeting_id:
        return None
    if _hdr(headers, "x-bbb-user-online").lower() == "false":       # a session of someone who already left
        return None
    return Identity(user_id=user_id[:128], user_name=(_hdr(headers, "x-bbb-user-name") or "Participant")[:80],
                    meeting_id=meeting_id[:128], ext_id=(_hdr(headers, "x-bbb-meeting-ext-id") or meeting_id)[:256],
                    meeting_name=_hdr(headers, "x-bbb-meeting-name")[:200],
                    moderator=_hdr(headers, "x-bbb-user-moderator").lower() == "true")


def origin_ok(cfg: Config, headers) -> bool:
    origin = headers.get("origin", "")
    if not origin:
        return False
    allowed = [o.rstrip("/") for o in cfg["auth"]["allowed_origins"] or []]
    if allowed:
        return origin.rstrip("/") in allowed
    host = headers.get("x-forwarded-host") or headers.get("host", "")
    return urllib.parse.urlsplit(origin).netloc == host


# ============================================================== room settings
SETTINGS_KEYS = ("auto_start", "stt_profile", "stt_model", "spoken_languages", "translation_languages",
                 "minutes_languages", "auto_minutes", "share_minutes_with_viewers", "extra_instructions")


def default_settings(cfg: Config) -> dict:
    r = cfg["rooms"]
    pid = cfg.default_profile
    # YAML reads an unquoted on/yes as True: accept both spellings
    return {"auto_start": str(r["transcription"]).lower() in ("on", "true", "yes", "1"),
            "stt_profile": pid, "stt_model": cfg.profiles[pid].default_model,
            "spoken_languages": clean_lang_list(r["spoken_languages"]),
            "translation_languages": clean_lang_list(r["translation_languages"]),
            "minutes_languages": clean_lang_list(r["minutes_languages"]) or ["en"],
            "auto_minutes": bool(r["auto_minutes"]),
            "share_minutes_with_viewers": bool(r["allow_viewer_minutes"]),
            "extra_instructions": ""}


def validate_settings(cfg: Config, current: dict, patch: dict) -> dict:
    if not isinstance(patch, dict):
        raise HTTPException(400, "settings must be a JSON object")
    out = dict(current)
    for k, v in patch.items():
        if k not in SETTINGS_KEYS:
            raise HTTPException(400, f"unknown setting {k}")
        if k in ("auto_start", "auto_minutes", "share_minutes_with_viewers"):
            out[k] = bool(v)
        elif k == "stt_profile":
            if v not in cfg.profiles:
                raise HTTPException(400, f"unknown speech-to-text profile {v}")
            out[k] = v
            if out.get("stt_model") not in cfg.profiles[v].models:
                out["stt_model"] = cfg.profiles[v].default_model
        elif k == "stt_model":
            out[k] = str(v)
        elif k in ("spoken_languages", "translation_languages", "minutes_languages"):
            if not isinstance(v, list) or any(norm_lang(str(x)) == "" for x in v):
                raise HTTPException(400, f"{k} must be a list of supported language codes")
            out[k] = clean_lang_list(v)
        elif k == "extra_instructions":
            out[k] = str(v or "")[:2000]
    if out["stt_model"] not in cfg.profiles[out["stt_profile"]].models:
        raise HTTPException(400, f"model {out['stt_model']} is not offered by profile {out['stt_profile']}")
    lim = int(cfg["translation"]["max_languages"])
    if len(out["translation_languages"]) > lim:
        raise HTTPException(400, f"at most {lim} translation languages")
    if not out["minutes_languages"]:
        out["minutes_languages"] = ["en"]
    out["minutes_languages"] = out["minutes_languages"][:3]
    return out


# ============================================================== runtime rooms
class Conn:
    def __init__(self, ws: WebSocket, ident: Identity, seg_cfg: dict):
        self.ws = ws
        self.ident = ident
        self.read_lang = ""
        self.speak = ""
        self.mic = False
        self.last_lang = ""
        self.seg = Segmenter(**seg_cfg)
        self.queue: asyncio.Queue = asyncio.Queue()
        self.warned_slow = False

    async def send(self, msg: dict):
        try:
            await self.ws.send_json(msg)
        except Exception:  # noqa: BLE001 - the other side hung up; the reader loop cleans up
            pass


@dataclass
class Room:
    id: str
    ext_id: str
    name: str
    settings: dict
    capturing: bool = False
    conns: set = field(default_factory=set)


class Hub:
    def __init__(self, cfg: Config, store: Store, stt: SttRouter, llm: Llm, translator: Translator,
                 bbb: BbbApi):
        self.cfg, self.store, self.stt, self.llm, self.translator, self.bbb = cfg, store, stt, llm, translator, bbb
        self.rooms: dict[str, Room] = {}
        self.ended_since: dict[str, float] = {}
        self.minutes_sem = asyncio.Semaphore(1)
        self.tasks: set[asyncio.Task] = set()

    def spawn(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)
        return t

    def room_settings(self, ext_id: str) -> dict:
        s = default_settings(self.cfg)
        stored = self.store.room_settings(ext_id)
        s.update({k: v for k, v in stored.items() if k in SETTINGS_KEYS})
        if s["stt_profile"] not in self.cfg.profiles:          # profile removed from the config since
            s["stt_profile"] = self.cfg.default_profile
        if s["stt_model"] not in self.cfg.profiles[s["stt_profile"]].models:
            s["stt_model"] = self.cfg.profiles[s["stt_profile"]].default_model
        return s

    async def room(self, ident: Identity) -> Room:
        r = self.rooms.get(ident.meeting_id)
        if r is None:
            settings = self.room_settings(ident.ext_id)
            capturing = settings["auto_start"]
            if self.bbb.configured:                             # create-time override: meta_liveminutes-autostart
                md = await self.bbb.metadata(ident.ext_id)
                flag = md.get("liveminutes-autostart", "").lower()
                if flag in ("true", "false"):
                    capturing = flag == "true"
            r = Room(id=ident.meeting_id, ext_id=ident.ext_id, name=ident.meeting_name, settings=settings,
                     capturing=capturing)
            self.rooms[ident.meeting_id] = r
        if ident.meeting_name and not r.name:
            r.name = ident.meeting_name
        return r

    def state(self, r: Room) -> dict:
        s = r.settings
        return {"type": "state", "capturing": r.capturing, "people": len(r.conns),
                "speakers": sum(1 for c in r.conns if c.mic),
                "translationLanguages": s["translation_languages"] if self.translator.enabled else [],
                "spokenLanguages": s["spoken_languages"], "minutesLanguages": s["minutes_languages"],
                "translationEnabled": self.translator.enabled}

    async def broadcast(self, r: Room, msg: dict):
        for c in list(r.conns):
            await c.send(msg)

    async def push_state(self, r: Room):
        await self.broadcast(r, self.state(r))

    # ---- speech ---------------------------------------------------------------
    def candidates(self, r: Room, c: Conn) -> list[str]:
        langs = list(r.settings["spoken_languages"])
        if c.speak and c.speak not in langs:
            langs.insert(0, c.speak)
        return langs

    async def worker(self, r: Room, c: Conn):
        while True:
            kind, audio = await c.queue.get()
            if kind is None:
                return
            try:
                s = r.settings
                cands = self.candidates(r, c)
                lang_hint = c.speak or (cands[0] if len(cands) == 1 else "")
                if kind == "partial":
                    if not c.queue.empty():
                        continue                         # something newer is waiting - stay live
                    res = await self.stt.transcribe(audio, profile_id=s["stt_profile"], model=s["stt_model"],
                                                    language=lang_hint, candidates=cands, final=False)
                    if res.text:
                        await self.broadcast(r, {"type": "partial", "speakerId": c.ident.user_id,
                                                 "speaker": c.ident.user_name, "lang": res.lang, "text": res.text})
                    continue
                res = await self.stt.transcribe(audio, profile_id=s["stt_profile"], model=s["stt_model"],
                                                language=lang_hint, candidates=cands, final=True)
                if not res.text:
                    await self.broadcast(r, {"type": "partial", "speakerId": c.ident.user_id, "text": ""})
                    continue
                if not r.capturing:                       # switched off while this sentence was in flight
                    continue
                lang = norm_lang(res.lang) or lang_hint or ""
                c.last_lang = lang or c.last_lang
                ts = time.time() - len(audio) / (RATE * 2)
                uid = await asyncio.to_thread(self.store.add_utterance, r.id, ts, c.ident.user_id,
                                              c.ident.user_name, lang, res.text)
                await self.publish(r, uid, c.ident, lang, res.text, ts)
            except Exception as e:  # noqa: BLE001 - one bad sentence never stops the speaker's stream
                log.warning("sentence from %s failed: %s", c.ident.user_name, e)
                await c.send({"type": "error", "code": "stt", "message": f"Speech recognition failed: {e}"[:300]})

    async def publish(self, r: Room, uid, ident: Identity, lang: str, text: str, ts: float, test=False,
                      only: Conn | None = None):
        msg = {"type": "caption", "id": uid, "speakerId": ident.user_id, "speaker": ident.user_name,
               "lang": lang, "text": text, "tr": {}, "ts": int(ts * 1000), "test": test}
        if only:
            await only.send(msg)
        else:
            await self.broadcast(r, msg)
        targets = r.settings["translation_languages"]
        if not (self.translator.enabled and targets):
            return
        try:
            tr = await self.translator.translate(text, lang, targets)
        except Exception as e:  # noqa: BLE001 - the original subtitle is already shown
            log.warning("translation failed (original still shown): %s", e)
            return
        if not tr:
            return
        if not test:
            await asyncio.to_thread(self.store.set_translations, uid, tr)
        out = {"type": "caption_tr", "id": uid, "tr": tr}
        if only:
            await only.send(out)
        else:
            await self.broadcast(r, out)

    # ---- minutes --------------------------------------------------------------
    def queue_minutes(self, meeting_id: str, ext_id: str, kind: str, langs: list[str], by: str) -> int:
        mins_id = self.store.new_minutes(meeting_id, ext_id, kind, langs, by)
        self.spawn(self.run_minutes(mins_id))
        return mins_id

    async def notify_minutes(self, mins_id: int):
        m = self.store.minutes(mins_id)
        if m and (r := self.rooms.get(m["meetingId"])):
            await self.broadcast(r, {"type": "minutes", "id": mins_id, "status": m["status"], "kind": m["kind"]})

    async def run_minutes(self, mins_id: int):
        async with self.minutes_sem:
            m = self.store.minutes(mins_id)
            if not m:
                return
            meeting = self.store.meeting(m["meetingId"])
            utts = self.store.utterances(m["meetingId"])
            if not meeting:
                self.store.update_minutes(mins_id, "error", error="the meeting record no longer exists")
                return
            self.store.update_minutes(mins_id, "writing")
            await self.notify_minutes(mins_id)
            settings = self.room_settings(m["extId"])
            mc = self.cfg["minutes"]
            try:
                data = await asyncio.to_thread(
                    generate, self.llm, meeting, utts, m["langs"], timezone=self.cfg["server"]["timezone"],
                    insights=bool(mc["insights"]), extra_instructions=settings["extra_instructions"],
                    max_tokens=int(mc["max_tokens"]), chunk_chars=int(mc["chunk_chars"]))
                self.store.update_minutes(mins_id, "done", data=data,
                                          error="; ".join(data.get("notes") or []) or None)
                log.info("minutes %d (%s) written for %s in %s", mins_id, m["kind"], m["meetingId"],
                         ",".join(data["minutes"]))
            except Exception as e:  # noqa: BLE001
                log.error("minutes %d failed: %s", mins_id, e)
                self.store.update_minutes(mins_id, "error", error=str(e)[:500])
            await self.notify_minutes(mins_id)

    def end_meeting(self, mid: str):
        meeting = self.store.meeting(mid)
        if not meeting or meeting["ended"]:
            return
        self.store.end_meeting(mid)
        n = self.store.count_utterances(mid)
        settings = self.room_settings(meeting["ext_id"])
        log.info("meeting %s (%s) ended with %d transcript line(s)", mid, meeting["name"], n)
        if not (self.cfg["minutes"]["enabled"] and settings["auto_minutes"] and n):
            return
        if n < int(self.cfg["minutes"]["min_utterances"]):
            sid = self.store.new_minutes(mid, meeting["ext_id"], "final", settings["minutes_languages"], "auto")
            self.store.update_minutes(sid, "skipped", error=f"only {n} transcript line(s); minutes need "
                                      f"{self.cfg['minutes']['min_utterances']}")
            log.info("meeting %s: minutes skipped (%d line(s))", mid, n)
            return
        self.queue_minutes(mid, meeting["ext_id"], "final", settings["minutes_languages"], "auto")

    async def watch_meetings(self):
        b = self.cfg["bbb"]
        while True:
            await asyncio.sleep(max(5, int(b["poll_seconds"])))
            try:
                await self._watch_once()
            except Exception as e:  # noqa: BLE001 - the watcher must never die
                log.error("meeting watcher: %s", e)

    async def _watch_once(self, now: float | None = None):
        now = now or time.time()
        grace = int(self.cfg["bbb"]["end_grace_seconds"])
        idle = int(self.cfg["rooms"]["idle_end_minutes"]) * 60
        for m in self.store.open_meetings():
            r = self.rooms.get(m["id"])
            if r and r.conns:
                self.store.seen(m["id"])
            if self.bbb.configured:
                # BBB is the authority; 'unknown' (API trouble) never ends a meeting
                if await self.bbb.meeting_state(m["ext_id"], m["id"]) != "ended":
                    self.ended_since.pop(m["id"], None)
                    continue
                first = self.ended_since.setdefault(m["id"], now)
                if now - first < grace:
                    continue
            elif (r and r.conns) or now - m["last_seen"] < idle:
                continue
            self.ended_since.pop(m["id"], None)
            if r:
                for c in list(r.conns):
                    await c.send({"type": "ended"})
            self.rooms.pop(m["id"], None)
            self.end_meeting(m["id"])

    async def retention(self):
        days = int(self.cfg["server"]["retention_days"])
        while days > 0:
            try:
                n = await asyncio.to_thread(self.store.purge, time.time() - days * 86400)
                if n:
                    log.info("retention: deleted %d meeting(s) older than %d days", n, days)
            except Exception as e:  # noqa: BLE001
                log.error("retention: %s", e)
            await asyncio.sleep(6 * 3600)


# ============================================================== application
def create_app(cfg: Config, *, store: Store | None = None, stt: SttRouter | None = None,
               llm: Llm | None = None, bbb_http: httpx.AsyncClient | None = None,
               background: bool = True) -> FastAPI:
    http = bbb_http or httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0), verify=tls_verify(cfg["bbb"]))
    store = store or Store(f"{cfg['server']['data_dir'].rstrip('/')}/live-minutes.db")
    llm = llm or Llm(cfg["llm"], http_async=httpx.AsyncClient(), http_sync=httpx.Client())
    stt = stt or SttRouter(cfg, http=httpx.AsyncClient())
    hub_box: dict = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        hub = Hub(cfg, store, stt, llm, Translator(llm, cfg["translation"]), BbbApi(cfg["bbb"], http))
        hub_box["hub"] = hub
        app.state.hub = hub
        if cfg["auth"]["mode"] == "dev":
            log.warning("auth.mode=dev: identities come from query parameters. NEVER use this in production.")
        if not hub.bbb.configured:
            log.warning("bbb.url/secret not set: a meeting counts as ended after %s idle minute(s)",
                        cfg["rooms"]["idle_end_minutes"])
        if not llm.configured:
            log.warning("llm not configured: translation and minutes are unavailable")
        await stt.start()
        if background:
            hub.spawn(hub.watch_meetings())
            hub.spawn(hub.retention())
            for mid in store.unfinished_minutes():          # interrupted by a restart
                hub.spawn(hub.run_minutes(mid))
        yield
        for t in list(hub.tasks):
            t.cancel()
        await stt.close()

    app = FastAPI(title="Live Minutes", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)

    def hub() -> Hub:
        return hub_box["hub"]

    def ident(request: Request) -> Identity:
        i = identify(cfg, request.headers, request.client.host if request.client else "", request.query_params)
        if not i:
            raise HTTPException(403, "not a verified participant of a running meeting")
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") and not origin_ok(cfg, request.headers):
            raise HTTPException(403, "cross-origin request refused")
        store.touch_meeting(i.meeting_id, i.ext_id, i.meeting_name, i.user_id, i.user_name, i.moderator)
        return i

    def moderator(i: Identity = Depends(ident)) -> Identity:
        if not i.moderator:
            raise HTTPException(403, "only a moderator can do this")
        return i

    def can_read_minutes(i: Identity, h: Hub) -> bool:
        return i.moderator or h.room_settings(i.ext_id)["share_minutes_with_viewers"]

    # ---- public ---------------------------------------------------------------
    @app.get("/health")
    async def health():
        # public through nginx: configuration state only, nothing about meetings or people
        h = hub()
        return {"ok": True, "service": "live-minutes", "version": __version__,
                "llm": h.llm.configured, "bbb_api": h.bbb.configured}

    # ---- session --------------------------------------------------------------
    @app.get("/api/session")
    async def session(i: Identity = Depends(ident)):
        h = hub()
        r = await h.room(i)
        return {"user": {"id": i.user_id, "name": i.user_name, "moderator": i.moderator},
                "meeting": {"id": i.meeting_id, "name": r.name},
                "state": h.state(r),
                "settings": r.settings if i.moderator else None,
                "profiles": [p.public() for p in cfg.profiles.values()] if i.moderator else None,
                "languages": LANG_NAMES,
                "features": {"translation": h.translator.enabled,
                             "minutes": bool(cfg["minutes"]["enabled"]) and h.llm.configured,
                             "pdf": _pdf_available()},
                "canReadMinutes": can_read_minutes(i, h), "version": __version__}

    @app.put("/api/room/settings")
    async def put_settings(body: dict, i: Identity = Depends(moderator)):
        h = hub()
        r = await h.room(i)
        r.settings = validate_settings(cfg, r.settings, body)
        await asyncio.to_thread(store.save_room_settings, i.ext_id, r.settings, i.user_name)
        await h.push_state(r)
        return {"settings": r.settings, "state": h.state(r)}

    @app.post("/api/room/capture")
    async def capture(body: dict, i: Identity = Depends(moderator)):
        h = hub()
        r = await h.room(i)
        r.capturing = bool(body.get("on"))
        log.info("room %s: transcription %s by %s", r.id, "ON" if r.capturing else "off", i.user_name)
        if not r.capturing:
            for c in r.conns:
                c.seg.flush()
        await h.push_state(r)
        return h.state(r)

    @app.post("/api/stt/test")
    async def stt_test(body: dict, i: Identity = Depends(moderator)):
        h = hub()
        pid, model = h.stt.resolve(str(body.get("profile") or ""), str(body.get("model") or ""))
        t = time.time()
        try:
            silence = b"\x00\x00" * (RATE // 2)
            await h.stt.providers[pid].transcribe(silence, "", [], model)
            return {"ok": True, "profile": pid, "model": model, "ms": int((time.time() - t) * 1000)}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "profile": pid, "model": model, "error": str(e)[:300]}

    # ---- transcript -----------------------------------------------------------
    @app.get("/api/transcript")
    async def transcript(after: int = 0, i: Identity = Depends(ident)):
        items = await asyncio.to_thread(store.utterances, i.meeting_id, after)
        return {"meetingId": i.meeting_id, "items": items}

    @app.get("/api/transcript/download")
    async def transcript_download(format: str = "txt", lang: str = "", i: Identity = Depends(ident)):
        if format not in ("txt", "md"):
            raise HTTPException(400, "format must be txt or md")
        meeting = store.meeting(i.meeting_id) or {"name": i.meeting_name, "started": time.time()}
        text = render.transcript_text(meeting, store.utterances(i.meeting_id), format, norm_lang(lang))
        return Response(text.encode("utf-8"), media_type="text/markdown" if format == "md" else "text/plain",
                        headers={"Content-Disposition": f'attachment; filename="transcript.{format}"'})

    # ---- minutes --------------------------------------------------------------
    @app.get("/api/minutes")
    async def minutes_list(i: Identity = Depends(ident)):
        h = hub()
        if not can_read_minutes(i, h):
            return {"items": [], "canRead": False}
        items = await asyncio.to_thread(store.minutes_for_room, i.ext_id)
        for it in items:
            it["current"] = it["meetingId"] == i.meeting_id
        return {"items": items, "canRead": True}

    @app.post("/api/minutes")
    async def minutes_now(i: Identity = Depends(moderator)):
        h = hub()
        if not (cfg["minutes"]["enabled"] and h.llm.configured):
            raise HTTPException(503, "minutes are not available: no LLM is configured on the server")
        if store.busy_minutes(i.meeting_id):
            raise HTTPException(409, "minutes for this meeting are already being written")
        if store.count_utterances(i.meeting_id) == 0:
            raise HTTPException(409, "nothing has been transcribed in this meeting yet")
        r = await h.room(i)
        mid = h.queue_minutes(i.meeting_id, i.ext_id, "draft", r.settings["minutes_languages"], i.user_name)
        await h.notify_minutes(mid)
        return {"id": mid}

    def _owned(mins_id: int, i: Identity, h: Hub) -> dict:
        m = store.minutes(mins_id)
        if not m or m["extId"] != i.ext_id:
            raise HTTPException(404, "no such minutes for this room")
        if not can_read_minutes(i, h):
            raise HTTPException(403, "minutes are visible to moderators only in this room")
        return m

    @app.get("/api/minutes/{mins_id}")
    async def minutes_get(mins_id: int, i: Identity = Depends(ident)):
        m = _owned(mins_id, i, hub())
        m["current"] = m["meetingId"] == i.meeting_id
        return m

    @app.post("/api/minutes/{mins_id}/regenerate")
    async def minutes_regen(mins_id: int, i: Identity = Depends(moderator)):
        h = hub()
        m = _owned(mins_id, i, h)
        if store.busy_minutes(m["meetingId"]):
            raise HTTPException(409, "minutes for this meeting are already being written")
        meeting = store.meeting(m["meetingId"])
        kind = "final" if meeting and meeting["ended"] else "draft"
        r_settings = h.room_settings(i.ext_id)
        new_id = h.queue_minutes(m["meetingId"], i.ext_id, kind, r_settings["minutes_languages"], i.user_name)
        await h.notify_minutes(new_id)
        return {"id": new_id}

    @app.get("/api/minutes/{mins_id}/download")
    async def minutes_download(mins_id: int, format: str = "md", lang: str = "", i: Identity = Depends(ident)):
        m = _owned(mins_id, i, hub())
        if m["status"] != "done" or not m["data"]:
            raise HTTPException(409, f"these minutes are {m['status']}")
        docs = m["data"]["minutes"]
        lg = norm_lang(lang) or next(iter(docs))
        if lg not in docs:
            raise HTTPException(404, f"no {lg} copy of these minutes")
        draft = m["kind"] == "draft"
        meta = m["data"]["meta"]
        stem = f"minutes-{time.strftime('%Y%m%d', time.gmtime(meta.get('started') or 0))}-{lg}"
        if format == "md":
            body, ctype = render.to_markdown(docs[lg], meta, lg, draft).encode("utf-8"), "text/markdown"
        elif format == "html":
            body, ctype = render.to_html(docs[lg], meta, lg, draft).encode("utf-8"), "text/html"
        elif format == "docx":
            body = await asyncio.to_thread(render.to_docx, docs[lg], meta, lg, draft)
            ctype = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        elif format == "pdf":
            try:
                body = await asyncio.to_thread(render.to_pdf, docs[lg], meta, lg, draft)
            except render.PdfUnavailable as e:
                raise HTTPException(501, str(e)) from e
            ctype = "application/pdf"
        else:
            raise HTTPException(400, "format must be md, html, docx or pdf")
        return Response(body, media_type=ctype,
                        headers={"Content-Disposition": f'attachment; filename="{stem}.{format}"'})

    # ---- websocket ------------------------------------------------------------
    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        i = identify(cfg, ws.headers, ws.client.host if ws.client else "", ws.query_params)
        if not i:
            await ws.close(code=4401)
            return
        if cfg["auth"]["mode"] != "dev" and not origin_ok(cfg, ws.headers):
            log.warning("refused websocket from origin %r (auth.allowed_origins)", ws.headers.get("origin"))
            await ws.close(code=4403)
            return
        h = hub()
        await ws.accept()
        store.touch_meeting(i.meeting_id, i.ext_id, i.meeting_name, i.user_id, i.user_name, i.moderator)
        r = await h.room(i)
        c = Conn(ws, i, cfg["stt"]["segmenter"])
        r.conns.add(c)
        task = asyncio.create_task(h.worker(r, c))
        await c.send({"type": "ready", "moderator": i.moderator, "user": {"id": i.user_id, "name": i.user_name}})
        await h.push_state(r)
        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                data = msg.get("bytes")
                if data is not None:
                    if not (r.capturing and c.mic) or len(data) > MAX_AUDIO_FRAME or len(data) % 2:
                        continue
                    for kind, payload in c.seg.feed(data):
                        if kind == "dropped":
                            continue
                        if kind == "partial" and c.queue.qsize() >= 2:
                            continue                        # behind: skip this preview, a newer one follows
                        if c.queue.qsize() >= MAX_QUEUED:
                            if not c.warned_slow:
                                c.warned_slow = True
                                log.error("speech from %s arrives faster than it is transcribed; dropping",
                                          i.user_name)
                                await c.send({"type": "error", "code": "slow",
                                              "message": "The speech-to-text server cannot keep up; "
                                                         "some of your speech was not transcribed."})
                            continue
                        c.queue.put_nowait((kind, payload))
                    continue
                try:
                    j = json.loads(msg.get("text") or "")
                except ValueError:
                    continue
                t = j.get("type")
                if t in ("hello", "prefs"):
                    c.read_lang = norm_lang(j.get("lang")) if j.get("lang") != "orig" else "orig"
                    c.speak = norm_lang(j.get("speak"))
                elif t == "mic":
                    on = bool(j.get("on"))
                    if c.mic and not on:
                        for ev in c.seg.flush():
                            c.queue.put_nowait(ev)
                    if on != c.mic:
                        c.mic = on
                        await h.push_state(r)
                elif t == "test":
                    await h.publish(r, f"test-{time.time():.3f}", i, "en", TEST_TEXT, time.time(),
                                    test=True, only=c)
                elif t == "ping":
                    await c.send({"type": "pong"})
        except WebSocketDisconnect:
            pass
        finally:
            for ev in c.seg.flush():
                c.queue.put_nowait(ev)
            c.queue.put_nowait((None, None))
            r.conns.discard(c)
            await h.push_state(r)
            try:
                await asyncio.wait_for(task, timeout=60)          # let the last sentence be stored
            except (asyncio.TimeoutError, asyncio.CancelledError):
                task.cancel()

    @app.exception_handler(HTTPException)
    async def http_error(_req, exc: HTTPException):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)

    return app


def _pdf_available() -> bool:
    try:
        import weasyprint  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False
