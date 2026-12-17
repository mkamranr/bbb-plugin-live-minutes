"""Live Minutes - companion server for the BigBlueButton LiveMinutes plugin.

Receives each participant's microphone audio from the plugin, turns it into
subtitles (speech-to-text), keeps a who-said-what transcript, translates
subtitles on request and writes meeting minutes with an LLM.
"""

__version__ = "0.1.0"
