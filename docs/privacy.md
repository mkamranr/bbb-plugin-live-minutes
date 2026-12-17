# Privacy

Live Minutes records what people say. Before switching it on, make sure your organisation's rules and
the law where you operate allow it, and that participants are told.

## What is collected

| Data | Where | Kept |
|---|---|---|
| Microphone audio | sent from each browser to the server, processed in memory | **never stored**; sent to an external speech-to-text API only if you configure one |
| Transcript: speaker name, BigBlueButton user ID, time, text, translations | server database | until `server.retention_days` after the meeting ended (0 = forever) |
| Minutes (drafts and final) | server database | same as the transcript |
| Room settings | server database | until changed |
| Personal subtitle preferences | the participant's browser (localStorage) | until cleared |

Text sent to the language model (transcript excerpts for minutes and translation) leaves the server if
`llm.base_url` points to an external service. For fully on-premises operation use the built-in
faster-whisper engine and a self-hosted model (vLLM, Ollama ...).

## When audio is captured

Only while all of these are true:

- a moderator switched transcription on for the meeting (or the room / meeting was configured to start
  it automatically),
- the participant is connected to audio and **unmuted**,
- the participant has not switched off "Transcribe my microphone" in the panel's settings.

While transcription is on, every participant sees a notice (`showTranscriptionNotice`, on by default).
Each person can opt out with "Transcribe my microphone"; they then appear in no transcript line.

## Who can read what

- Subtitles and the live transcript: everyone in the meeting.
- Minutes: moderators; viewers too only if a moderator enables "Let viewers read the minutes" for the room.
- Previous sessions: participants of a later meeting of the **same room** (same external meeting ID)
  under the same rules. Rooms that reuse one meeting ID for unrelated groups share their history.
- Server administrators can read the database.

## Deleting data

Ended meetings are purged automatically after `retention_days`. To delete everything immediately, stop
the server and remove the data volume (`docker compose down -v`), or delete `live-minutes.db` in
`data_dir`.
