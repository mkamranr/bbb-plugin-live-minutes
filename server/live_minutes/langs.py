"""Languages, writing systems and text clean-up shared by STT, translation and minutes."""
from __future__ import annotations

import re

LANG_NAMES: dict[str, str] = {
    "en": "English", "ar": "Arabic", "fr": "French", "es": "Spanish", "de": "German",
    "it": "Italian", "pt": "Portuguese", "nl": "Dutch", "ru": "Russian", "uk": "Ukrainian",
    "pl": "Polish", "tr": "Turkish", "fa": "Persian", "ur": "Urdu", "hi": "Hindi",
    "bn": "Bengali", "ml": "Malayalam", "ta": "Tamil", "zh": "Chinese", "ja": "Japanese",
    "ko": "Korean", "id": "Indonesian", "ms": "Malay", "tl": "Filipino", "sw": "Swahili",
    "he": "Hebrew", "el": "Greek", "sv": "Swedish",
}
RTL_LANGS = {"ar", "fa", "ur", "he"}

_ALIAS = {name.lower(): code for code, name in LANG_NAMES.items()}
_ALIAS.update({"filipino (tagalog)": "tl", "tagalog": "tl", "chinese (simplified)": "zh", "farsi": "fa"})


def norm_lang(code: str | None) -> str:
    """'English' / 'en-US' / 'EN' -> 'en'; unknown -> ''."""
    c = (code or "").strip().lower()
    if not c:
        return ""
    if c in _ALIAS:
        return _ALIAS[c]
    c = re.split(r"[-_]", c)[0][:3]
    return c if c in LANG_NAMES else ""


def clean_lang_list(values, limit: int = 32) -> list[str]:
    out: list[str] = []
    for v in values if isinstance(values, (list, tuple)) else []:
        c = norm_lang(str(v))
        if c and c not in out:
            out.append(c)
    return out[:limit]


# writing system of each language, for the language guard
LANG_SCRIPT = {"ar": "arab", "fa": "arab", "ur": "arab", "he": "hebr", "ru": "cyrl", "uk": "cyrl",
               "el": "grek", "hi": "deva", "bn": "beng", "ml": "mlym", "ta": "taml", "zh": "hani",
               "ja": "hani", "ko": "hang"}


def char_script(ch: str) -> str:
    o = ord(ch)
    if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0x08A0 <= o <= 0x08FF or 0xFB50 <= o <= 0xFEFF:
        return "arab"
    if 0x0590 <= o <= 0x05FF:
        return "hebr"
    if o < 0x250:
        return "latn"
    if 0x0370 <= o <= 0x03FF:
        return "grek"
    if 0x0400 <= o <= 0x04FF:
        return "cyrl"
    if 0x0900 <= o <= 0x097F:
        return "deva"
    if 0x0980 <= o <= 0x09FF:
        return "beng"
    if 0x0B80 <= o <= 0x0BFF:
        return "taml"
    if 0x0D00 <= o <= 0x0D7F:
        return "mlym"
    if 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF:
        return "hang"
    if 0x3040 <= o <= 0x30FF or 0x4E00 <= o <= 0x9FFF:
        return "hani"
    return "other"


def foreign_script(text: str, langs) -> bool:
    """True when 30 %+ of the letters are in a writing system none of `langs` uses.

    Speech recognisers sometimes answer in the wrong script (an Arabic sentence
    written out in Hindi letters). Latin is always allowed: names and technical
    terms are commonly written in it whatever the language."""
    allowed = {LANG_SCRIPT.get(code, "latn") for code in (langs or [])} | {"latn"}
    letters = [char_script(ch) for ch in text if ch.isalpha()]
    return bool(letters) and sum(1 for s in letters if s not in allowed) / len(letters) >= 0.3


def is_rtl_text(text: str) -> bool:
    """Dominant-script direction: RTL only when RTL letters OUTNUMBER LTR letters.

    First-strong-character rules (dir=auto) make an Arabic sentence that starts
    with an English product name render left-to-right; counting avoids that."""
    rtl = ltr = 0
    for ch in text or "":
        if not ch.isalpha():
            continue
        s = char_script(ch)
        if s in ("arab", "hebr"):
            rtl += 1
        else:
            ltr += 1
    return rtl > ltr


# Phrases speech recognisers invent on silence or noise. Never shown, never minuted.
HALLUCINATIONS = re.compile(
    r"^\s*(thank you\.?|thanks for watching\.?|you\.?|bye\.?|\.+|"
    r"subtitles by.*|amara\.org.*|music|\[music\]|\(music\)|h?m+\.?|uh+\.?|ah+\.?|"
    r"(?:don'?t forget to )?(?:like and )?subscribe.*|"
    "اشترك.*|"                                    # "subscribe" (ar)
    "شكراً?\\.?|"                                 # "thanks" alone (ar)
    "ترجمة.*|"                                    # "translation by ..." (ar)
    "موسيقى"                                 # "music" (ar)
    r")\s*$", re.I)

_SOUND_ONLY = re.compile(r"^[(\[][^)\]]*[)\]][.!?؟]?$")              # "(applause)" = a sound, not speech


def clean_transcript(text: str) -> str:
    """Whitespace-normalised text, or '' when it is a known hallucination or only a sound tag."""
    t = " ".join(str(text or "").split())
    t = re.sub(r"<\|?[a-z]{2}(?:-[A-Z]{2})?\|?>", "", t).strip()        # stray language tokens
    if not t or HALLUCINATIONS.match(t) or _SOUND_ONLY.match(t):
        return ""
    return t


def script_lang(text: str, candidates) -> str:
    """Best guess of the language from the script, among `candidates`; '' if unknown."""
    letters = [char_script(ch) for ch in text if ch.isalpha()]
    if not letters:
        return ""
    best, best_n = "", 0
    for code in candidates or []:
        sc = LANG_SCRIPT.get(code, "latn")
        n = sum(1 for s in letters if s == sc)
        if n > best_n:
            best, best_n = code, n
    return best
