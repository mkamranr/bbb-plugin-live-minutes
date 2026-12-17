# Contributing

Issues and pull requests are welcome. Please keep changes small and covered by tests.

## Layout

```
plugin/   React + TypeScript plugin, one source tree built twice (BigBlueButton 3.0 and 4.0)
server/   Python companion server (FastAPI)
deploy/   Docker, nginx snippet, install-bbb.sh, example configuration
docs/     architecture, configuration, privacy
```

## Server

```bash
cd server
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"            # add [whisper] for the built-in engine, [pdf] for PDF export
pytest -q
```

The tests run offline: speech-to-text and the language model are replaced by fakes, and no test may
reach the network. Run locally with `auth.mode: dev` and open
`ws://127.0.0.1:8125/ws?user=u1&name=Ann&meeting=m1&mod=1` with any WebSocket client.

## Plugin

```bash
cd plugin
npm ci
npm run typecheck        # both SDK lines
npm test                 # unit tests of src/lib
npm run build-bundle     # dist/bbb30 and dist/bbb40
npm start                # dev server on :4701 serving the 4.0 build and manifest.json
```

The SDK is installed twice under npm aliases (`sdk-bbb30`, `sdk-bbb40`); webpack maps the import
`bigbluebutton-html-plugin-sdk` to one of them. Code must compile against both - feature-detect APIs that
only exist in 4.0 (see `uiCommands.sidekickArea.panel.open` in `src/main.tsx`).

To try a build in a real meeting, serve it over HTTPS and create the meeting with
`pluginManifests=[{"url":"https://<host>/plugins/LiveMinutes/manifest.json"}]`.

## Rules

- Text direction follows the dominant script of a line, never its first character.
- Every user-visible string goes through `src/lib/i18n.ts` (English and Arabic).
- Nothing secret in the plugin manifest or plugin settings: browsers read them.
- A failure must be visible (an error message in the panel or a log line), never a silently empty result.
- `test_release.py` keeps the tree free of organisation-specific names; do not weaken it.

By contributing you agree that your contribution is licensed under LGPL-3.0-or-later.
