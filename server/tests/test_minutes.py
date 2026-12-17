"""Minutes generation, fallbacks, bilingual merge and every export format."""
import io
import json
import zipfile

import pytest

from conftest import MINUTES_EN, FakeLlm
from live_minutes.minutes import render
from live_minutes.minutes.generate import build_record, generate, tzinfo
from live_minutes.minutes.normalize import merge, normalize

MEETING = {"id": "int-1", "name": "Weekly sync", "started": 1_760_000_000.0, "ended": 1_760_001_800.0,
           "participants": {"u1": {"name": "Alice", "moderator": True}, "u2": {"name": "Bob", "moderator": False}}}
UTTS = [{"ts": 1_760_000_005.0 + i * 10, "speaker": "Alice" if i % 2 == 0 else "Bob",
         "text": f"Point number {i} about the budget.", "tr": {}} for i in range(6)]


def test_record_has_times_speakers_and_moderators():
    rec, start, end, people = build_record(MEETING, UTTS, tzinfo("UTC"))
    assert "[00:00:05] Alice: Point number 0 about the budget." in rec
    assert "Moderators: Alice" in rec and people == ["Alice", "Bob"]
    assert end - start == 1800


def test_generate_bilingual_keeps_structure_from_first_language():
    out = generate(FakeLlm(), MEETING, UTTS, ["en", "ar"])
    en, ar = out["minutes"]["en"], out["minutes"]["ar"]
    assert en["title"] == "Budget review" and ar["title"] == "مراجعة الميزانية"
    assert en["log"][0]["at"] == "00:00:05"                 # brackets stripped
    assert ar["log"][0]["at"] == "00:00:05"                 # never taken from the translation
    assert ar["actions"][0]["due_date"] == "2026-05-01"
    assert en["actions"][1]["due_date"] == ""               # not a date -> dropped
    assert out["meta"]["languages"] == ["en", "ar"] and not out["notes"]


def test_language_instruction_names_the_first_language():
    llm = FakeLlm()
    generate(llm, MEETING, UTTS, ["fr"], extra_instructions="Call the budget 'the plan'.")
    minutes_prompt = llm.systems[0]
    assert "write every text value of the JSON in French" in minutes_prompt
    assert "Call the budget 'the plan'." in minutes_prompt
    assert "OUTPUT: exactly one JSON object" in minutes_prompt      # the contract is always present


def test_empty_model_answer_falls_back_to_verbatim_log():
    llm = FakeLlm()
    llm.minutes_reply = json.dumps({"title": "Meeting", "headline": "No substantive discussion.",
                                    "topics": [], "log": []})
    out = generate(llm, MEETING, UTTS, ["en"])
    en = out["minutes"]["en"]
    assert len(en["log"]) == len(UTTS) and en["log"][0]["speaker"] == "Alice"
    assert out["notes"] and "verbatim" in out["notes"][0]


def test_failed_translation_keeps_first_language_and_says_so():
    llm = FakeLlm()
    llm.fail_translate = True
    out = generate(llm, MEETING, UTTS, ["en", "ar"])
    assert list(out["minutes"]) == ["en"] and "Arabic copy failed" in out["notes"][0]


def test_insights_switched_off_are_emptied():
    out = generate(FakeLlm(), MEETING, UTTS, ["en"], insights=False)
    assert not any(out["minutes"]["en"]["insights"].values())


def test_long_meeting_is_condensed_first():
    llm = FakeLlm()
    long_utts = [{"ts": 1_760_000_000.0 + i, "speaker": "Alice", "text": "word " * 40, "tr": {}}
                 for i in range(400)]
    generate(llm, MEETING, long_utts, ["en"], chunk_chars=20000)
    notes_calls = [c for c in llm.calls if c[1].startswith("You take detailed factual notes")]
    assert len(notes_calls) >= 3


def test_invalid_json_is_retried_once():
    llm = FakeLlm()
    replies = ["sorry, here you go: not json", json.dumps(MINUTES_EN)]
    llm.chat = lambda system, user, max_tokens=0, temperature=None: replies.pop(0)
    out = generate(llm, MEETING, UTTS, ["en"])
    assert out["minutes"]["en"]["title"] == "Budget review" and not replies


def test_normalize_caps_and_defaults():
    n = normalize({"topics": [{"title": "t"}] * 30, "attendees": []}, ["Alice"])
    assert len(n["topics"]) == 12 and n["attendees"] == [{"name": "Alice", "role": ""}]
    assert n["title"] == "Meeting"


def test_merge_falls_back_to_base_text():
    assert merge({"a": "x", "b": ["y"]}, {"a": "  ", "b": []}) == {"a": "x", "b": ["y"]}


# ---------------------------------------------------------------- exports
@pytest.fixture(scope="module")
def doc():
    return generate(FakeLlm(), MEETING, UTTS, ["en", "ar"])


def test_markdown_export(doc):
    md = render.to_markdown(doc["minutes"]["en"], doc["meta"], "en", draft=True)
    assert md.startswith("# Budget review") and "Draft" in md and "| Send the report | Bob | 2026-05-01 |" in md


def test_html_export_is_rtl_for_arabic_and_escaped(doc):
    m = dict(doc["minutes"]["ar"], title="<script>x</script>")
    h = render.to_html(m, doc["meta"], "ar")
    assert 'dir="rtl"' in h and "<script>x" not in h and "&lt;script&gt;" in h


def test_docx_export_marks_arabic_runs_rtl(doc):
    data = render.to_docx(doc["minutes"]["ar"], doc["meta"], "ar")
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
    assert "<w:bidi/>" in xml and "<w:rtl/>" in xml and "<w:bidiVisual/>" in xml
    assert "مراجعة الميزانية" in xml


def test_docx_export_english_has_no_rtl(doc):
    data = render.to_docx(doc["minutes"]["en"], doc["meta"], "en")
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
    assert "<w:bidiVisual/>" not in xml and "Budget review" in xml


def test_pdf_export_or_loud_refusal(doc):
    try:
        import weasyprint  # noqa: F401
    except Exception:  # noqa: BLE001
        with pytest.raises(render.PdfUnavailable, match="WeasyPrint"):
            render.to_pdf(doc["minutes"]["en"], doc["meta"], "en")
        return
    assert render.to_pdf(doc["minutes"]["ar"], doc["meta"], "ar").startswith(b"%PDF")


def test_transcript_export_uses_translation_when_asked():
    utts = [{"ts": 1_760_000_010.0, "speaker": "Alice", "text": "Hello", "tr": {"ar": "مرحبا"}}]
    assert "[00:00:10] Alice: Hello" in render.transcript_text(MEETING, utts, "txt")
    assert "مرحبا" in render.transcript_text(MEETING, utts, "md", "ar")
