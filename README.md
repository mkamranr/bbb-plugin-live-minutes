<div align="center">

# Live Minutes

**A BigBlueButton plugin for live subtitles, speaker-attributed transcripts and AI-generated meeting minutes, all inside the meeting.**

[![BigBlueButton plugin](https://img.shields.io/badge/BigBlueButton-plugin-2F6FDE?style=for-the-badge)](https://bigbluebutton.org)
[![BigBlueButton 3.0 | 4.0](https://img.shields.io/badge/BigBlueButton-3.0%20%7C%204.0-0F70D7?style=for-the-badge)](https://docs.bigbluebutton.org)
[![License: LGPL-3.0](https://img.shields.io/badge/license-LGPL--3.0--or--later-blue?style=for-the-badge)](LICENSE)

[![Plugin SDK](https://img.shields.io/badge/plugin%20SDK-0.0.x%20%7C%200.1.x%20%7C%201.0--beta-informational?style=flat-square)](https://github.com/bigbluebutton/bigbluebutton-html-plugin-sdk)
[![TypeScript](https://img.shields.io/badge/TypeScript-React-3178C6?style=flat-square&logo=typescript&logoColor=white)](plugin)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](server)
[![Docker](https://img.shields.io/badge/Docker-amd64%20%7C%20arm64-2496ED?style=flat-square&logo=docker&logoColor=white)](deploy)
[![RTL](https://img.shields.io/badge/i18n-English%20%7C%20Arabic%20(RTL)-success?style=flat-square)](docs/configuration.md)

[Features](#features) ·
[How it works](#how-it-works) ·
[Deployment](#deployment) ·
[Configuration](#configuration) ·
[Documentation](#documentation) ·
[Contributing](#contributing)

</div>

---

## Overview

Live Minutes is a [BigBlueButton](https://bigbluebutton.org) plugin built on the official
[BigBlueButton HTML plugin SDK](https://github.com/bigbluebutton/bigbluebutton-html-plugin-sdk).
It adds three things to every meeting: live subtitles while people speak, a full transcript that records
who said what, and structured meeting minutes written by a language model. All three appear in a
BigBlueButton side panel; nothing has to be opened outside the meeting.

The speech-to-text engine and the language model are your choice. Everything can run on your own
infrastructure, offline, with no third-party service involved.

## Features

| | |
|---|---|
| **Live subtitles** | Shown under the meeting as people speak, with an "is speaking" preview line. Each viewer can read them in their own language. |
| **Transcript** | Speaker-attributed and timestamped. Downloadable as text or Markdown. |
| **Meeting minutes** | Objective, key takeaways, attendees, topics, decisions, action items with owner and due date, pending matters, next meeting, discussion log, and an optional insights section. |
| **Drafts and finals** | Moderators can write a draft at any point. Final minutes are written automatically when the meeting ends. |
| **Exports** | Markdown, HTML, Word (`.docx`) and PDF. |
| **Multilingual** | Minutes in one or more languages from the same meeting, e.g. English and Arabic. Full right-to-left layout in the UI, the minutes and the documents. |
| **Pluggable speech-to-text** | Built-in [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (CPU or GPU, works offline) or any OpenAI-compatible `/v1/audio/transcriptions` API. Profiles have fallback chains. |
| **Any LLM** | Any OpenAI-compatible chat API: vLLM, Ollama, LiteLLM, OpenAI and others. |
| **Room memory** | Settings and past minutes are kept per room. Minutes from earlier sessions are shown the next time the room is opened. |
| **Privacy by design** | Audio is captured only while transcription is on and the person is unmuted. Everyone sees a notice, anyone can opt out, and audio is never stored. Retention is configurable. |
| **BigBlueButton 3.0 and 4.0** | One source tree, two builds, one for each SDK line. |

## How it works

```
 Participant browser               BigBlueButton server                    Live Minutes server
 +----------------------+   wss   +------------------------------+        +----------------------+
 | LiveMinutes plugin   | ------> | nginx                        | -----> | FastAPI  :8125       |
 |  own microphone      |         |  /bigbluebutton/live-minutes/|  key   |  speech-to-text      |
 |  subtitles, panel    |         |  auth_request -> bbb-web     |        |  translation, minutes|
 +----------------------+         +------------------------------+        |  SQLite              |
                                                                           +----------------------+
```

BigBlueButton plugins run in the browser and cannot access the meeting audio. Each participant's browser
therefore sends **its own microphone** to a small companion server, so every line is attributed to its
speaker exactly. Access is checked by **BigBlueButton itself**: nginx confirms the participant's session
with bbb-web before any request reaches the server. No extra accounts, passwords or keys are ever
exposed to the browser. See [docs/architecture.md](docs/architecture.md).

## Deployment

### Requirements

| Component | Requirement |
|---|---|
| BigBlueButton | 3.0 or 4.0, with root access to the server |
| Live Minutes server | Docker with Compose v2, on the BigBlueButton host or a separate machine. A CPU runs the smaller Whisper models; an NVIDIA GPU is recommended for larger models or many simultaneous speakers. |
| Language model | Any OpenAI-compatible chat endpoint (for minutes and translation) |
| Build machine | Node.js 20+ and npm, to build the plugin bundle |

### Step 1: Get the code

```bash
git clone https://github.com/mkamranr/bbb-plugin-live-minutes.git
cd bbb-plugin-live-minutes
```

### Step 2: Build the plugin

```bash
cd plugin
npm ci
npm run build-bundle          # produces dist/bbb30/ and dist/bbb40/
cd ..
```

The installer picks the build that matches your BigBlueButton version automatically.

### Step 3: Configure the server

```bash
cd deploy
cp .env.example .env && chmod 600 .env
cp config.example.yaml config.yaml
```

Edit `.env`:

```dotenv
COMPOSE_PROFILES=cpu                                  # or gpu (NVIDIA, amd64)
LM_BBB_URL=https://bbb.example.com/bigbluebutton/
LM_BBB_SECRET=<output of: sudo bbb-conf --secret>
LM_LLM_URL=http://host.docker.internal:11434/v1       # your OpenAI-compatible endpoint
LM_LLM_MODEL=llama3.1:8b
LM_LLM_API_KEY=
```

Review `config.yaml`, at minimum the speech-to-text profiles (`stt.profiles`) and `server.timezone`.
Every option is documented inline and in [docs/configuration.md](docs/configuration.md).

### Step 4: Connect BigBlueButton

Run this on the BigBlueButton server, from the repository folder:

```bash
# Live Minutes server on this host (default: http://127.0.0.1:8125)
sudo bash deploy/install-bbb.sh

# or: Live Minutes server on another machine
sudo bash deploy/install-bbb.sh --backend http://10.0.0.5:8125
```

The installer:

1. detects the BigBlueButton version and installs the matching bundle to
   `/var/www/bigbluebutton-default/assets/plugins/LiveMinutes/`,
2. registers the plugin for all new meetings (`pluginManifests` in `bbb-web.properties`),
3. adds an nginx route that admits only participants of a running meeting (it rolls back if `nginx -t` fails),
4. creates a proxy key in `/etc/bigbluebutton/live-minutes.key`,
5. runs an end-to-end check with a temporary meeting.

Existing files are backed up to `/root/live-minutes-backup-<timestamp>/`.

### Step 5: Start the server

Copy the proxy key into `deploy/.env` on the server machine:

```bash
echo "LM_PROXY_KEY=$(sudo cat /etc/bigbluebutton/live-minutes.key)"   # on the BigBlueButton host
```

Then start it:

```bash
cd deploy
docker compose up -d --build
docker compose logs -f            # the first start downloads the speech model
```

If the server runs on a separate machine, add the BigBlueButton host's address to
`auth.trusted_peers` in `config.yaml`, and allow only that host through the firewall on port 8125.

### Step 6: Verify

```bash
curl -s https://bbb.example.com/bigbluebutton/live-minutes/health
sudo bash deploy/install-bbb.sh          # safe to re-run: it repeats the end-to-end check
```

| Check result | Meaning |
|---|---|
| `101` | Working end to end |
| `401` | BigBlueButton rejected the session |
| `403` | Proxy key, `trusted_peers` or `allowed_origins` mismatch |
| `502` | The Live Minutes server is not running or not reachable |

Then start a **new** meeting. A moderator opens the **Live Minutes** panel and selects
**Start transcription**.

### Updating

```bash
git pull
(cd plugin && npm ci && npm run build-bundle)
sudo bash deploy/install-bbb.sh
(cd deploy && docker compose up -d --build)
```

### Uninstalling

```bash
sudo bash deploy/install-bbb.sh --remove       # plugin, nginx route and registration
(cd deploy && docker compose down)             # add -v to delete all stored transcripts and minutes
```

### Running without Docker

```bash
pip install "./server[whisper,pdf]"      # PDF export also needs Pango and fonts from your OS packages
live-minutes --config /etc/live-minutes/config.yaml --host 127.0.0.1 --port 8125
```

## Configuration

Settings live in three places. Secrets are only ever stored on the server.

| Scope | Where | What |
|---|---|---|
| **Administrator** | `/etc/bigbluebutton/bbb-html5.yml` → `public.plugins` | Server path, subtitles on by default, transcription notice |
| **Administrator** | `deploy/config.yaml` + `deploy/.env` | Speech-to-text engines and models, LLM, BigBlueButton API, retention, room defaults |
| **Moderator** | In the meeting: **Live Minutes → Settings** | Engine and model for this room (with **Test engine**), spoken languages, translation languages, minutes languages, automatic minutes, viewer access, extra instructions |
| **Participant** | In the meeting: **Live Minutes → Settings** | Subtitle visibility and language, text size, "Transcribe my microphone" |

```yaml
# /etc/bigbluebutton/bbb-html5.yml  (BigBlueButton 4.0)
public:
  plugins:
    - name: LiveMinutes
      settings:
        serverPath: /bigbluebutton/live-minutes
        showSubtitlesByDefault: true
        showTranscriptionNotice: true
```

To start transcription automatically for a single meeting, pass `meta_liveminutes-autostart=true` on
the `create` API call.

## Compatibility

| BigBlueButton | Plugin SDK | Build | Notes |
|---|---|---|---|
| 4.0 | `^0.1.5 \|\| ^1.0.0-beta.1` | `dist/bbb40` | Full feature set, including admin settings and an options-menu entry |
| 3.0 | `~0.0.73` | `dist/bbb30` | Admin settings use their defaults (the 3.0 SDK has no plugin settings) |

**Known limitations**

- The plugin captures the browser's default microphone. The plugin SDK does not expose the device
  selected in BigBlueButton's audio dialog. Headsets are recommended.
- Dial-in (phone) participants are not transcribed.
- Speaker names are the names participants joined with.

## Documentation

| Document | Contents |
|---|---|
| [Architecture](docs/architecture.md) | Components, authentication flow, audio path, WebSocket protocol, HTTP API, minutes pipeline |
| [Configuration](docs/configuration.md) | Every setting, speech-to-text and LLM examples, nginx |
| [Privacy](docs/privacy.md) | What is collected, when audio is captured, who can read what, retention |
| [BigBlueButton community](docs/contributing-to-bbb.md) | Listing the plugin with the BigBlueButton project |

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup. Both test
suites run offline:

```bash
cd server && pip install -e ".[test]" && pytest -q
cd plugin && npm ci && npm run typecheck && npm test
```

## License

Live Minutes is licensed under the [GNU Lesser General Public License v3.0 or later](LICENSE), the same
license used by BigBlueButton plugins. The [GPL-3.0](COPYING) text it builds on is included.

<div align="center">
<sub>Built for the <a href="https://bigbluebutton.org">BigBlueButton</a> open-source community.
BigBlueButton is a trademark of BigBlueButton Inc.; this project is not affiliated with or endorsed by it.</sub>
</div>
