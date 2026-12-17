"""Minutes JSON -> Markdown / HTML / DOCX / PDF, and transcript -> text / Markdown.

All formats walk the same `sections()` list, so they always contain the same
content. Right-to-left languages (Arabic, Persian, Urdu, Hebrew) get a
right-to-left document: `dir="rtl"` in HTML/PDF, bidi paragraphs and runs and
right-to-left tables in DOCX.
"""
from __future__ import annotations

import datetime as dt
import html
import io

from ..langs import RTL_LANGS, is_rtl_text
from .generate import hms, tzinfo
from .labels import labels


def _when(meta: dict) -> tuple[str, str, str]:
    tz = tzinfo(meta.get("timezone") or "UTC")
    s = dt.datetime.fromtimestamp(float(meta.get("started") or 0), tz)
    e = dt.datetime.fromtimestamp(float(meta.get("ended") or meta.get("started") or 0), tz)
    mins = max(1, round((e - s).total_seconds() / 60))
    return s.strftime("%Y-%m-%d"), f"{s.strftime('%H:%M')}-{e.strftime('%H:%M')} {s.tzname()}", str(mins)


def sections(m: dict, meta: dict, lang: str, draft: bool = False) -> list[tuple]:
    """[(kind, payload)] with kind in title/sub/para/kv/h/bullets/table."""
    L = labels(lang)
    date, time, mins = _when(meta)
    out: list[tuple] = [("title", m.get("title") or L["minutes"])]
    if m.get("subtitle"):
        out.append(("sub", m["subtitle"]))
    if draft:
        out.append(("note", L["draft"]))
    out.append(("kv", [(L["date"], date), (L["time"], time), (L["duration"], f"{mins} {L['minutes_unit']}"),
                       (L["participants"], ", ".join(meta.get("people") or []) or L["none"])]))
    if m.get("headline"):
        out.append(("lead", m["headline"]))
    if m.get("objective"):
        out += [("h", L["objective"]), ("para", m["objective"])]
    if m.get("takeaways"):
        out += [("h", L["takeaways"]), ("bullets", m["takeaways"])]
    if m.get("attendees"):
        out += [("h", L["attendees"]),
                ("bullets", [a["name"] + (f" - {a['role']}" if a.get("role") else "") for a in m["attendees"]])]
    if m.get("topics"):
        out.append(("h", L["topics"]))
        for i, t in enumerate(m["topics"], 1):
            out.append(("h3", f"{i}. {t['title']}"))
            if t.get("summary"):
                out.append(("para", t["summary"]))
            if t.get("outcome"):
                out.append(("para_b", f"{L['outcome']}: {t['outcome']}"))
    if m.get("decisions"):
        out += [("h", L["decisions"]), ("table", [L["decisions"], L["condition"]],
                                        [[d["text"], d.get("condition", "")] for d in m["decisions"]])]
    if m.get("actions"):
        out += [("h", L["actions"]), ("table", [L["actions"], L["owner"], L["due"]],
                                      [[a["text"], a.get("owner", ""), a.get("due_date") or a.get("due", "")]
                                       for a in m["actions"]])]
    if m.get("pending"):
        out += [("h", L["pending"]), ("table", [L["pending"], L["needed"], L["owner"]],
                                      [[p["text"], p.get("needed", ""), p.get("owner", "")] for p in m["pending"]])]
    nm = m.get("next_meeting") or {}
    if any(nm.values()):
        out += [("h", L["next_meeting"]),
                ("para", " - ".join(x for x in (nm.get("date"), nm.get("time"), nm.get("purpose")) if x))]
    ins = m.get("insights") or {}
    if any(ins.get(k) for k in ("considerations", "questions", "agenda", "glossary")):
        out.append(("h", L["insights"]))
        if ins.get("considerations"):
            out += [("h3", L["considerations"]),
                    ("bullets", [f"{c['title']}: {c['text']}" for c in ins["considerations"]])]
        if ins.get("questions"):
            out += [("h3", L["questions"]), ("bullets", ins["questions"])]
        if ins.get("agenda"):
            out += [("h3", L["agenda"]),
                    ("bullets", [a["item"] + (f" - {a['purpose']}" if a.get("purpose") else "") for a in ins["agenda"]])]
        if ins.get("glossary"):
            out += [("h3", L["glossary"]), ("bullets", [f"{g['term']}: {g['meaning']}" for g in ins["glossary"]])]
    if m.get("log"):
        out += [("h", L["log"]), ("table", ["", "", ""],
                                  [[e.get("at", ""), e.get("speaker", ""), e.get("point", "")] for e in m["log"]])]
    out.append(("foot", L["generated"]))
    return out


# ---------------------------------------------------------------- Markdown
def _md_cell(v: str) -> str:
    return str(v or "").replace("|", "\\|").replace("\n", " ")


def to_markdown(m: dict, meta: dict, lang: str, draft: bool = False) -> str:
    out: list[str] = []
    for kind, *p in sections(m, meta, lang, draft):
        if kind == "title":
            out.append(f"# {p[0]}\n")
        elif kind == "sub":
            out.append(f"*{p[0]}*\n")
        elif kind == "note":
            out.append(f"> **{p[0]}**\n")
        elif kind == "kv":
            out.append("\n".join(f"- **{k}:** {v}" for k, v in p[0]) + "\n")
        elif kind == "lead":
            out.append(f"**{p[0]}**\n")
        elif kind == "h":
            out.append(f"## {p[0]}\n")
        elif kind == "h3":
            out.append(f"### {p[0]}\n")
        elif kind in ("para", "para_b"):
            out.append((f"**{p[0]}**" if kind == "para_b" else p[0]) + "\n")
        elif kind == "bullets":
            out.append("\n".join(f"- {x}" for x in p[0]) + "\n")
        elif kind == "table":
            head, rows = p
            if not any(head):
                head = [""] * len(head)
            out.append("| " + " | ".join(_md_cell(h) for h in head) + " |")
            out.append("|" + "---|" * len(head))
            out += ["| " + " | ".join(_md_cell(c) for c in r) + " |" for r in rows]
            out.append("")
        elif kind == "foot":
            out.append(f"---\n*{p[0]}*\n")
    return "\n".join(out)


# ---------------------------------------------------------------- HTML (and PDF)
CSS = """
@page { size: A4; margin: 18mm 16mm; }
body { font-family: "Noto Sans", "Noto Naskh Arabic", "DejaVu Sans", Arial, sans-serif; font-size: 10.5pt;
       color: #1f2933; line-height: 1.45; }
h1 { font-size: 20pt; margin: 0 0 2pt; color: #0b3d62; }
.sub { color: #52606d; margin: 0 0 8pt; }
.note { background: #fff4d6; border: 1px solid #f0c36d; padding: 4pt 8pt; margin: 6pt 0; }
.kv { border-collapse: collapse; margin: 6pt 0 10pt; }
.kv td { padding: 1pt 10pt 1pt 0; vertical-align: top; }
.kv td:first-child { color: #52606d; white-space: nowrap; }
.lead { font-weight: bold; font-size: 11.5pt; margin: 8pt 0; }
h2 { font-size: 13pt; color: #0b3d62; border-bottom: 1px solid #cbd2d9; padding-bottom: 2pt; margin: 14pt 0 6pt; }
h3 { font-size: 11pt; margin: 8pt 0 3pt; }
table.grid { border-collapse: collapse; width: 100%; margin: 4pt 0 8pt; }
table.grid th, table.grid td { border: 1px solid #cbd2d9; padding: 3pt 5pt; vertical-align: top; text-align: start; }
table.grid th { background: #eef2f6; }
.foot { margin-top: 16pt; color: #7b8794; font-size: 8.5pt; border-top: 1px solid #e4e7eb; padding-top: 4pt; }
"""


def _e(v) -> str:
    return html.escape(str(v or ""))


def _d(v) -> str:
    """dir attribute for a cell whose language may differ from the document (names, terms)."""
    return ' dir="rtl"' if is_rtl_text(str(v or "")) else ' dir="auto"'


def to_html(m: dict, meta: dict, lang: str, draft: bool = False) -> str:
    rtl = lang in RTL_LANGS
    body: list[str] = []
    for kind, *p in sections(m, meta, lang, draft):
        if kind == "title":
            body.append(f"<h1>{_e(p[0])}</h1>")
        elif kind == "sub":
            body.append(f'<p class="sub">{_e(p[0])}</p>')
        elif kind == "note":
            body.append(f'<p class="note">{_e(p[0])}</p>')
        elif kind == "kv":
            body.append('<table class="kv">' + "".join(
                f"<tr><td>{_e(k)}</td><td{_d(v)}>{_e(v)}</td></tr>" for k, v in p[0]) + "</table>")
        elif kind == "lead":
            body.append(f'<p class="lead">{_e(p[0])}</p>')
        elif kind == "h":
            body.append(f"<h2>{_e(p[0])}</h2>")
        elif kind == "h3":
            body.append(f"<h3>{_e(p[0])}</h3>")
        elif kind == "para":
            body.append(f"<p>{_e(p[0])}</p>")
        elif kind == "para_b":
            body.append(f"<p><b>{_e(p[0])}</b></p>")
        elif kind == "bullets":
            body.append("<ul>" + "".join(f"<li{_d(x)}>{_e(x)}</li>" for x in p[0]) + "</ul>")
        elif kind == "table":
            head, rows = p
            th = ("<tr>" + "".join(f"<th>{_e(h)}</th>" for h in head) + "</tr>") if any(head) else ""
            body.append('<table class="grid">' + th + "".join(
                "<tr>" + "".join(f"<td{_d(c)}>{_e(c)}</td>" for c in r) + "</tr>" for r in rows) + "</table>")
        elif kind == "foot":
            body.append(f'<p class="foot">{_e(p[0])}</p>')
    return (f'<!doctype html><html lang="{_e(lang)}" dir="{"rtl" if rtl else "ltr"}"><head><meta charset="utf-8">'
            f"<title>{_e(m.get('title') or 'Minutes')}</title><style>{CSS}</style></head><body>"
            + "\n".join(body) + "</body></html>")


class PdfUnavailable(RuntimeError):
    pass


def to_pdf(m: dict, meta: dict, lang: str, draft: bool = False) -> bytes:
    try:
        from weasyprint import HTML
    except Exception as e:  # noqa: BLE001 - not installed, or its system libraries are missing
        raise PdfUnavailable(f"PDF export needs WeasyPrint (included in the Docker image): {e}") from e
    return HTML(string=to_html(m, meta, lang, draft)).write_pdf()


# ---------------------------------------------------------------- DOCX
def to_docx(m: dict, meta: dict, lang: str, draft: bool = False) -> bytes:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    rtl = lang in RTL_LANGS
    doc = Document()
    sec = doc.sections[0]
    if rtl:
        sec._sectPr.append(OxmlElement("w:bidi"))
    normal = doc.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(10.5)
    rf = normal.element.get_or_add_rPr().get_or_add_rFonts()
    for k in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(k), "Arial")

    def para(p, text_rtl: bool | None = None):
        if rtl if text_rtl is None else text_rtl:
            ppr = p._p.get_or_add_pPr()
            if ppr.find(qn("w:bidi")) is None:
                ppr.insert(0, OxmlElement("w:bidi"))
        return p

    def run(p, text, size=10.5, bold=False, italic=False, color="1F2933"):
        r = p.add_run(str(text or ""))
        r.bold, r.italic = bold, italic
        r.font.size = Pt(size)
        r.font.color.rgb = RGBColor.from_string(color)
        rpr = r._r.get_or_add_rPr()
        if rtl or is_rtl_text(str(text or "")):
            szcs = OxmlElement("w:szCs")
            szcs.set(qn("w:val"), str(int(size * 2)))
            rpr.append(szcs)
            if bold:
                rpr.append(OxmlElement("w:bCs"))
            rpr.append(OxmlElement("w:rtl"))
        return r

    def P(text="", size=10.5, bold=False, italic=False, color="1F2933", after=4, style=None):
        p = para(doc.add_paragraph(style=style))
        p.paragraph_format.space_after = Pt(after)
        if text:
            run(p, text, size, bold, italic, color)
        return p

    def table(head, rows):
        t = doc.add_table(rows=0, cols=len(head))
        t.style = "Table Grid"
        if rtl:
            t._tbl.tblPr.append(OxmlElement("w:bidiVisual"))
        if any(head):
            cells = t.add_row().cells
            for c, h in zip(cells, head):
                run(para(c.paragraphs[0]), h, 9.5, bold=True)
        for r in rows:
            cells = t.add_row().cells
            for c, v in zip(cells, r):
                run(para(c.paragraphs[0], is_rtl_text(str(v)) or rtl), v, 9.5)
        doc.add_paragraph()

    for kind, *p in sections(m, meta, lang, draft):
        if kind == "title":
            P(p[0], 20, bold=True, color="0B3D62", after=2)
        elif kind == "sub":
            P(p[0], 11, italic=True, color="52606D", after=6)
        elif kind == "note":
            P(p[0], 10, bold=True, color="8A5A00")
        elif kind == "kv":
            for k, v in p[0]:
                q = P(after=1)
                run(q, f"{k}: ", 10, bold=True, color="52606D")
                run(q, v, 10)
        elif kind == "lead":
            P(p[0], 11.5, bold=True, after=8)
        elif kind == "h":
            P(p[0], 13.5, bold=True, color="0B3D62", after=4).paragraph_format.space_before = Pt(10)
        elif kind == "h3":
            P(p[0], 11, bold=True, after=2)
        elif kind == "para":
            P(p[0])
        elif kind == "para_b":
            P(p[0], bold=True)
        elif kind == "bullets":
            for x in p[0]:
                run(para(doc.add_paragraph(style="List Bullet"), is_rtl_text(x) or rtl), x)
        elif kind == "table":
            table(*p)
        elif kind == "foot":
            P(p[0], 8.5, italic=True, color="7B8794")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- transcript
def transcript_text(meeting: dict, utts: list[dict], fmt: str = "txt", lang: str = "") -> str:
    """Who said what. `lang` picks a stored translation where one exists."""
    start = float(meeting.get("started") or (utts[0]["ts"] if utts else 0))
    lines = []
    if fmt == "md":
        lines += [f"# {meeting.get('name') or 'Meeting'} - transcript", ""]
    for u in utts:
        text = (u.get("tr") or {}).get(lang) or u["text"] if lang else u["text"]
        if fmt == "md":
            lines.append(f"**[{hms(u['ts'] - start)}] {u['speaker']}:** {text}  ")
        else:
            lines.append(f"[{hms(u['ts'] - start)}] {u['speaker']}: {text}")
    return "\n".join(lines) + "\n"
