# Architecture

## Pieces

| Piece | Runs in | Job |
|---|---|---|
| `plugin/` | each participant's browser, loaded by BigBlueButton | microphone capture, subtitle bar, side panel (Live, Transcript, Minutes, Settings) |
| nginx snippet | BigBlueButton server | lets only participants of a running meeting reach the server, tells it who they are |
| `server/` | anywhere (Docker) | speech-to-text, translation, transcript store, minutes, meeting-end detection |

## Who is calling: authentication

The plugin never sends a password or key. Every request and the WebSocket carry the participant's
BigBlueButton **session token** (`?sessionToken=`), read from the plugin SDK when the connection opens.

1. nginx sends an `auth_request` sub-request to bbb-web
   (`/bigbluebutton/connection/checkGraphqlAuthorization`) with that token and the browser's cookies.
2. bbb-web answers 401 for an unknown token, or 200 with the verified user ID, name, moderator flag,
   meeting IDs and meeting name.
3. nginx forwards the request to the server with those values as `X-BBB-*` headers plus the shared
   `X-LM-Proxy-Key`, and removes the browser's cookies.
4. The server accepts the headers only with the right key, from a trusted address, and (for the
   WebSocket) from an allowed browser origin. A session of someone who has already left is refused.

Everything the server does is scoped by those verified values: a participant only ever reaches the room
of the meeting they are in, and moderator actions check the moderator flag from bbb-web.

## Audio path

- The plugin taps the default microphone with an AudioWorklet (ScriptProcessor fallback), downsamples
  to 16 kHz mono and sends 100 ms frames of 16-bit PCM over the WebSocket.
- It does so only while: the WebSocket is open, a moderator has switched transcription on, the person
  is in audio and **unmuted** (from the SDK's talking indicator), and they have not switched off
  "transcribe me". After muting it keeps listening for 1.5 s so the last word is not cut.
- The server only accepts audio from a connection that announced its microphone and while the room is
  capturing; otherwise frames are dropped.
- A voice-activity segmenter cuts speech into sentences (500 ms of silence ends one, 12 s forces a cut).
  Each sentence goes to the room's speech-to-text profile; on failure the profile's `fallback` chain is
  tried. While someone is still talking, a partial line is shown every 800 ms.
- Because every person sends only their own voice, the speaker of each line is known exactly.

Audio is never written to disk.

## WebSocket protocol (`/ws`)

Client to server (JSON text frames, plus binary audio frames):

| type | fields |
|---|---|
| `hello` | `lang` (subtitle language), `speak` (language hint) |
| `prefs` | same as hello, when changed |
| `mic` | `on` |
| `test` | show a sample subtitle to this person only (checks the subtitle display) |
| `ping` | |

Server to client:

| type | meaning |
|---|---|
| `ready` | session accepted; identity, room state |
| `state` | capturing, people, speakers, room settings |
| `partial` | live text of someone still talking |
| `caption` | a finished sentence (id, speaker, language, text) |
| `caption_tr` | translations for a caption, sent when ready |
| `minutes` | a minutes document changed status |
| `ended` | the meeting ended |
| `error` | a readable problem (engine failure, queue full ...) |
| `pong` | |

Close codes: 4401 not a participant, 4403 refused (origin, key or peer).

## HTTP API

All under the nginx prefix (`/bigbluebutton/live-minutes`), all scoped to the caller's room:

| Route | Who |
|---|---|
| `GET /health` | anyone (no meeting data) |
| `GET /api/session` | participant |
| `PUT /api/room/settings`, `POST /api/room/capture`, `POST /api/stt/test` | moderator |
| `GET /api/transcript`, `GET /api/transcript/download?format=txt\|md&lang=` | participant |
| `GET /api/minutes`, `GET /api/minutes/{id}`, `GET /api/minutes/{id}/download?format=md\|html\|docx\|pdf&lang=` | moderator, or anyone when the room shares minutes |
| `POST /api/minutes`, `POST /api/minutes/{id}/regenerate` | moderator |

## Minutes

1. The transcript is turned into a timestamped, speaker-labelled record.
2. Long records are condensed into notes part by part (`minutes.chunk_chars`).
3. The model writes the minutes as JSON in the first minutes language (fixed set of sections; see
   `server/live_minutes/minutes/prompt.py`). Invalid JSON is retried once.
4. The result is normalised (caps, dates, speaker names). If the model returns nothing usable, the
   minutes fall back to the verbatim record - minutes are never silently empty.
5. Each further language is a translation of the first; times, dates and names are kept from the
   original so both versions agree.
6. One section walker renders Markdown, HTML (shown in the panel), Word and PDF, right-to-left where
   the language needs it.

Drafts (moderator, any time) and final minutes (meeting end) are kept per room. A meeting that has ended
has no BigBlueButton page left to show anything in, so the Minutes tab lists the previous sessions of the
same room.

## Meeting end

With the BigBlueButton API configured the server calls `getMeetingInfo` for each open meeting. A meeting
counts as ended when BigBlueButton no longer knows it, reports a different internal ID (the room was
restarted), says it was ended, or has an end time. After `end_grace_seconds` the server closes the room,
tells connected browsers and queues the final minutes. API errors never end a meeting. Without the API
a room ends after `rooms.idle_end_minutes` with nobody connected.

## Storage

One SQLite database (`data_dir/live-minutes.db`, WAL mode): meetings, utterances (with translations),
room settings, minutes. Ended meetings older than `retention_days` are deleted with their transcript and
minutes.
