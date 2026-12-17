# Changelog

## 0.1.0 - unreleased

First version.

- Plugin for BigBlueButton 3.0 and 4.0: subtitle bar, side panel with Live, Transcript, Minutes and
  Settings tabs, CC button, English and Arabic interface, right-to-left text.
- Per-participant microphone capture, only while transcription is on and the person is unmuted;
  "Transcribe my microphone" opt-out and a notice for everyone while transcription runs.
- Companion server: voice-activity segmentation, speech-to-text profiles (built-in faster-whisper or any
  OpenAI-compatible transcription API) with fallback chains, live translation through any
  OpenAI-compatible chat API, SQLite transcript store with retention.
- Minutes: drafts on demand and final minutes when the meeting ends (BigBlueButton API or idle timeout),
  several languages per meeting, long-meeting condensation, verbatim fallback, Markdown / HTML / Word /
  PDF export, previous sessions of the same room.
- Deployment: CPU (amd64, arm64) and CUDA (amd64) images, docker compose, nginx snippet using
  BigBlueButton's own session check, `install-bbb.sh` with end-to-end check and `--remove`.
