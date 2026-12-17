# Configuration

There are three places to configure Live Minutes. Secrets are only ever in the third.

1. **Plugin settings in BigBlueButton** - read by every browser in the meeting.
2. **Room settings** - chosen by a moderator in the meeting, remembered per room.
3. **Server configuration** - `config.yaml` plus environment variables (`.env`).

## Plugin settings in BigBlueButton

BigBlueButton 4.0 passes plugin settings from `/etc/bigbluebutton/bbb-html5.yml`
(`public.plugins`, matched by the plugin name) to the plugin:

```yaml
public:
  plugins:
    - name: LiveMinutes
      settings:
        serverPath: /bigbluebutton/live-minutes   # where nginx exposes the server
        showSubtitlesByDefault: true              # for people who have not chosen yet
        showTranscriptionNotice: true             # banner while the meeting is transcribed
```

Restart BigBlueButton afterwards (`sudo bbb-conf --restart`). All three settings are optional; the values
above are the defaults. `serverPath` must be a path on the BigBlueButton host (`/...`); anything else is
ignored, so the plugin can never be pointed at another site.

The BigBlueButton 3.0 plugin SDK has no plugin settings: the 3.0 build always uses the defaults.

Do not put keys or passwords here - every participant's browser receives these values.

## Room settings (in the meeting)

A moderator opens **Live Minutes > Settings**:

| Setting | Meaning |
|---|---|
| Start transcription automatically in this room | otherwise a moderator presses **Start transcription** |
| Speech-to-text engine / model | one of the server's profiles (below) and one of its models; **Test engine** checks that the engine answers and how fast |
| Languages spoken in this room | helps detection; empty = detect automatically |
| Offer subtitles translated into | languages offered to viewers (each viewer picks one) |
| Write the minutes in | one or more; the first is written directly, the others are translated from it |
| Write final minutes automatically when the meeting ends | final minutes are written automatically |
| Let viewers read the minutes | otherwise only moderators see minutes |
| Extra instructions for the minutes | added to the minutes prompt, e.g. "use the agenda item numbers" |

Settings are stored per room, keyed by BigBlueButton's external meeting ID, which room systems such as
Greenlight and LMS integrations reuse for every session of the same room. The defaults for a room nobody
has configured come from `rooms:` in `config.yaml`.

### Start transcription automatically for one meeting

Add the create parameter `meta_liveminutes-autostart=true` (or `false`) when creating the meeting. It wins
over the room setting. This needs `bbb.url` and `bbb.secret` in the server configuration.

## Server configuration

`deploy/config.example.yaml` lists every option with a comment. Any value can read the environment:
`${NAME}` or `${NAME:-default}`. The server refuses to start on an invalid configuration and says why.

### Speech-to-text profiles

A profile is an engine plus the models a moderator may choose from:

```yaml
stt:
  default_profile: whisper-local
  profiles:
    - id: whisper-local            # runs inside the server, offline once the model is downloaded
      label: Whisper (this server)
      type: faster-whisper
      models: [small, medium, large-v3]
      default_model: small
      device: auto                 # cpu | cuda | auto
      compute_type: default        # int8 is a good choice on CPU
      download_root: /models
      preload: true
      max_loaded: 1
      fallback: cloud              # used when this profile fails (optional)

    - id: cloud                    # any OpenAI-compatible transcription API
      label: Cloud
      type: openai
      base_url: https://api.openai.com/v1
      api_key: ${OPENAI_API_KEY}
      models: [whisper-1]
      response_format: json
```

Compatible servers include OpenAI, Groq, vLLM (Whisper models), speaches / faster-whisper-server and the
whisper.cpp server. Use `response_format: verbose_json` where the server supports it: it reports the
detected language. Model names are offered to moderators exactly as written.

For faster-whisper, larger models are more accurate and slower: `small` is a reasonable start on a
CPU (`compute_type: int8`), `large-v3` wants a GPU. Every person talking at the same time uses the
engine, so size it for the number of simultaneous speakers, not participants.

Offline servers: copy a downloaded model folder into the `/models` volume and set `download_root`, or
list the folder path itself in `models`.

### Language model (minutes and translation)

```yaml
llm:
  base_url: http://host.docker.internal:11434/v1   # e.g. Ollama on the Docker host
  model: llama3.1:8b
  api_key: ${LM_LLM_API_KEY:-}
  extra_body: {}        # e.g. {chat_template_kwargs: {enable_thinking: false}} for reasoning models on vLLM
```

Minutes need a model that follows JSON instructions well; larger models write noticeably better minutes
and translations. Long meetings are condensed in parts (`minutes.chunk_chars`) before the minutes are
written. Without `llm.base_url` there are no translations and no minutes; subtitles and the transcript
still work.

### BigBlueButton API (meeting end)

With `bbb.url` and `bbb.secret` the server asks BigBlueButton every `poll_seconds` whether a meeting is
still running, and writes the final minutes `end_grace_seconds` after it ended. `checksum` must be one of
the algorithms bbb-web accepts (`supportedChecksumAlgorithms` in `bbb-web.properties`). For a private CA
set `ca_file`. Without the API the server treats a room as ended when nobody has been connected for
`rooms.idle_end_minutes`.

### Access

- `auth.mode: proxy` (always, in production): requests must come from an address in `trusted_peers`
  and carry the `proxy_key` that nginx adds. nginx adds it only after bbb-web confirmed the session.
- `auth.allowed_origins`: browser origins allowed to open the WebSocket. Empty means the page must be
  served by the same host the request went to, which is the case when nginx on the BigBlueButton server
  forwards it.
- `auth.mode: dev` trusts identity from query parameters and is only for local development.

### nginx

`install-bbb.sh` writes `/etc/bigbluebutton/nginx/live-minutes.nginx` from
`deploy/nginx/live-minutes.nginx.tpl`. To do it by hand, replace `__BACKEND__` with the server address
(`http://127.0.0.1:8125`) and `__KEY__` with the proxy key, then `nginx -t && systemctl reload nginx`.
The file contains the key: keep it readable by root only.
