"""BigBlueButton API client (checksum-signed): only what is needed to know when a meeting ended."""
from __future__ import annotations

import hashlib
import logging
import ssl
import urllib.parse
import xml.etree.ElementTree as ET

import httpx

log = logging.getLogger("live_minutes.bbb")


def tls_verify(cfg: dict):
    """httpx `verify` value from the bbb config section."""
    if cfg.get("ca_file"):
        return ssl.create_default_context(cafile=cfg["ca_file"])
    return bool(cfg.get("verify_tls", True))


class BbbApi:
    def __init__(self, cfg: dict, http: httpx.AsyncClient):
        url = str(cfg.get("url") or "").strip()
        if url and not url.endswith("/"):
            url += "/"
        if url and not url.endswith("api/"):
            url += "api/"
        self.url = url
        self.secret = str(cfg.get("secret") or "")
        self.algo = str(cfg.get("checksum") or "sha256")
        self.http = http

    @property
    def configured(self) -> bool:
        return bool(self.url and self.secret)

    def signed(self, call: str, params: dict) -> str:
        q = urllib.parse.urlencode(params)
        h = hashlib.new(self.algo, (call + q + self.secret).encode()).hexdigest()
        return f"{self.url}{call}?{q}{'&' if q else ''}checksum={h}"

    async def _get(self, call: str, params: dict) -> ET.Element:
        r = await self.http.get(self.signed(call, params), timeout=15)
        r.raise_for_status()
        root = ET.fromstring(r.text)
        return root

    async def meeting_state(self, ext_id: str, internal_id: str) -> str:
        """'running' | 'ended' | 'unknown' (API error) for one session of a room.

        The session has ended when BBB no longer knows the meeting, or when the
        meeting id now belongs to a newer session (a different internal id)."""
        try:
            root = await self._get("getMeetingInfo", {"meetingID": ext_id})
        except Exception as e:  # noqa: BLE001
            log.warning("getMeetingInfo(%s) failed: %s", ext_id, e)
            return "unknown"
        if (root.findtext("returncode") or "").upper() != "SUCCESS":
            key = (root.findtext("messageKey") or "").lower()
            if key in ("notfound", "invalidmeetingidentifier"):
                return "ended"
            log.warning("getMeetingInfo(%s): %s %s", ext_id, key, root.findtext("message"))
            return "unknown"
        if (root.findtext("internalMeetingID") or "") != internal_id:
            return "ended"
        if (root.findtext("hasBeenForciblyEnded") or "").lower() == "true":
            return "ended"
        if root.findtext("endTime") not in (None, "", "0"):
            return "ended"
        return "running"

    async def metadata(self, ext_id: str) -> dict:
        """The meeting's meta_* create parameters (lower-cased names), {} if unavailable."""
        try:
            root = await self._get("getMeetingInfo", {"meetingID": ext_id})
        except Exception:  # noqa: BLE001
            return {}
        md = root.find("metadata")
        return {child.tag.lower(): (child.text or "") for child in md} if md is not None else {}
