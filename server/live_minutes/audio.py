"""Audio: 16 kHz mono 16-bit PCM in, utterances out (energy VAD with an adaptive noise floor)."""
from __future__ import annotations

import collections
import io
import wave

import numpy as np

RATE = 16000
FRAME = 320                     # samples per 20 ms analysis frame
FRAME_BYTES = FRAME * 2
BYTES_PER_MS = RATE * 2 // 1000  # 32


def wav_bytes(pcm: bytes) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return b.getvalue()


def pcm_to_float(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


class Segmenter:
    """Cuts one speaker's stream on pauses.

    feed() returns a list of events:
      ("partial", pcm-so-far)  every partial_every_ms while someone is talking (live line)
      ("final", pcm)           a finished sentence (pause or max length reached)
      ("dropped", voiced_ms)   a click or cough too short to be speech
    """

    def __init__(self, silence_end_ms=500, max_utterance_ms=12000, preroll_ms=300,
                 min_voiced_ms=100, min_partial_ms=500, partials=True, partial_every_ms=800, **_):
        self.silence_end_ms = int(silence_end_ms)
        self.max_bytes = int(max_utterance_ms) * BYTES_PER_MS
        self.min_voiced_ms = int(min_voiced_ms)
        self.min_partial_bytes = int(min_partial_ms) * BYTES_PER_MS
        self.partials = bool(partials)
        self.partial_every_ms = int(partial_every_ms)
        self.buf = bytearray()
        self.utt = bytearray()
        self.in_speech = False
        self.silence_ms = 0
        self.since_partial = 0
        self.voiced_ms = 0
        self.floor = 250.0
        self.pre = collections.deque(maxlen=max(1, int(preroll_ms) // 20))

    def feed(self, pcm: bytes) -> list:
        out = []
        self.buf.extend(pcm)
        while len(self.buf) >= FRAME_BYTES:
            fr = bytes(self.buf[:FRAME_BYTES])
            del self.buf[:FRAME_BYTES]
            x = np.frombuffer(fr, dtype=np.int16).astype(np.float32)
            rms = float(np.sqrt(np.mean(x * x)) + 1e-6)
            speech = rms > max(3.0 * self.floor, 400.0)
            if not speech:
                self.floor = 0.95 * self.floor + 0.05 * rms
            if speech:
                if not self.in_speech:
                    for p in self.pre:              # keep the soft start of the first word
                        self.utt.extend(p)
                    self.pre.clear()
                self.in_speech = True
                self.silence_ms = 0
                self.voiced_ms += 20
                self.utt.extend(fr)
            elif self.in_speech:
                self.silence_ms += 20
                self.utt.extend(fr)
                if self.silence_ms >= self.silence_end_ms:
                    voiced = self.voiced_ms
                    u = self._cut()
                    if voiced >= self.min_voiced_ms:
                        out.append(("final", u))
                    elif voiced >= 60:
                        out.append(("dropped", voiced))
                    continue
            else:
                self.pre.append(fr)
            if self.in_speech:
                self.since_partial += 20
                if (self.partials and self.since_partial >= self.partial_every_ms
                        and len(self.utt) >= self.min_partial_bytes):
                    self.since_partial = 0
                    out.append(("partial", bytes(self.utt)))
                if len(self.utt) >= self.max_bytes:
                    out.append(("final", self._cut()))
        return out

    def flush(self) -> list:
        """End of stream (mute, disconnect): hand over a sentence still in progress."""
        if self.in_speech and self.voiced_ms >= self.min_voiced_ms:
            return [("final", self._cut())]
        self._cut()
        return []

    def _cut(self) -> bytes:
        u = bytes(self.utt)
        self.utt = bytearray()
        self.in_speech = False
        self.silence_ms = 0
        self.since_partial = 0
        self.voiced_ms = 0
        self.pre.clear()
        return u
