"""Rendu DOCX (python-docx) et PDF (ReportLab) des CV adaptés et des lettres de motivation."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

ACCENT_HEX = "1F4E79"
ACCENT = colors.HexColor("#" + ACCENT_HEX)
SECTION_TITLES = {
    "fr": {"summary": "Profil", "experiences": "Expériences professionnelles", "skills": "Compétences",
           "projects": "Projets", "education": "Formation", "languages": "Langues",
           "certifications": "Certifications", "interests": "Centres d'intérêt"},
    "en": {"summary": "Profile", "experiences": "Professional experience", "skills": "Skills",
           "projects": "Projects", "education": "Education", "languages": "Languages",
           "certifications": "Certifications", "interests": "Interests"},
}

_FONT = None


def _pdf_font() -> tuple[str, str]:
    """Police Unicode (DejaVu) si disponible, sinon Helvetica."""
    global _FONT
    if _FONT:
        return _FONT
    candidates = [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"),
    ]
    for regular, bold in candidates:
        if Path(regular).exists() and Path(bold).exists():
            pdfmetrics.registerFont(TTFont("SJ", regular))
            pdfmetrics.registerFont(TTFont("SJ-Bold", bold))
            _FONT = ("SJ", "SJ-Bold")
            return _FONT
    _FONT = ("Helvetica", "Helvetica-Bold")
    return _FONT


def _styles():
    regular, bold = _pdf_font()
    return {
        "name": ParagraphStyle("name", fontName=bold, fontSize=18, leading=22, textColor=ACCENT),
        "headline": ParagraphStyle("headline", fontName=regular, fontSize=11, leading=14, textColor=colors.HexColor("#333333")),
        "contact": ParagraphStyle("contact", fontName=regular, fontSize=8.5, leading=11, textColor=colors.HexColor("#555555")),
        "section": ParagraphStyle("section", fontName=bold, fontSize=11.5, leading=14, textColor=ACCENT, spaceBefore=8,
                                  spaceAfter=2),
        "item": ParagraphStyle("item", fontName=bold, fontSize=9.5, leading=12),
        "meta": ParagraphStyle("meta", fontName=regular, fontSize=8.5, leading=11, textColor=colors.HexColor("#666666")),
        "body": ParagraphStyle("body", fontName=regular, fontSize=9.5, leading=12.5, alignment=TA_JUSTIFY),
        "letter": ParagraphStyle("letter", fontName=regular, fontSize=10.5, leading=15, alignment=TA_JUSTIFY,
                                 spaceAfter=8),
        "right": ParagraphStyle("right", fontName=regular, fontSize=10.5, leading=14, alignment=TA_RIGHT),
        "bold": ParagraphStyle("bold", fontName=bold, fontSize=10.5, leading=14),
    }


def _bold_skills(text: str, skills: list[str]) -> str:
    """Échappe le texte puis met en gras (balises ReportLab) les compétences ciblées."""
    out = escape(text)
    for s in sorted(skills, key=len, reverse=True):
        out = re.sub(rf"(?<![\w>])({re.escape(escape(s))})(?![\w<])", r"<b>\1</b>", out, flags=re.I)
    return out


def _period(item: dict, lang: str) -> str:
    def fmt(d: str | None, year_only_month: str) -> str:
        # une date issue d'une année seule est stockée au 01/01 (début) ou au 01/12 (fin)
        if not d:
            return ""
        y, m = d[:4], d[5:7]
        return y if m == year_only_month or (m == "06" and year_only_month == "12") else f"{m}/{y}"

    if item.get("period_raw"):
        return item["period_raw"]
    start, end = fmt(item.get("start"), "01"), fmt(item.get("end"), "12")
    if item.get("current"):
        end = "aujourd'hui" if lang == "fr" else "present"
    return " – ".join(x for x in (start, end) if x)


# --------------------------------------------------------------------- CV
def _cv_blocks(cv: dict) -> list[tuple[str, list]]:
    """Représentation intermédiaire commune DOCX/PDF : [(section, [éléments])]."""
    lang = cv.get("language", "fr")
    blocks = []
    for section in cv.get("section_order", []):
        if section == "summary" and cv.get("summary"):
            blocks.append((section, [("text", cv["summary"])]))
        elif section == "experiences" and cv.get("experiences"):
            items = []
            for e in cv["experiences"]:
                head = " — ".join(x for x in (e.get("title"), e.get("organization")) if x)
                meta = " · ".join(x for x in (_period(e, lang), e.get("location")) if x)
                items.append(("entry", head, meta, e.get("bullets", [])))
            blocks.append((section, items))
        elif section == "skills" and cv.get("skills"):
            blocks.append((section, [("kv", g["category"], ", ".join(g["items"])) for g in cv["skills"]]))
        elif section == "projects" and cv.get("projects"):
            items = []
            for p in cv["projects"]:
                tech = ", ".join(p.get("technologies", []))
                items.append(("entry", p.get("name", ""), tech, [p["description"]] if p.get("description") else []))
            blocks.append((section, items))
        elif section == "education" and cv.get("education"):
            items = []
            for ed in cv["education"]:
                head = " — ".join(x for x in (ed.get("degree"), ed.get("institution")) if x)
                items.append(("entry", head, _period(ed, lang), ed.get("details", [])))
            blocks.append((section, items))
        elif section == "languages" and cv.get("languages"):
            blocks.append((section, [("text", " · ".join(
                f"{l['language']}{' : ' + l['level'] if l.get('level') else ''}" for l in cv["languages"]))]))
        elif section == "certifications" and cv.get("certifications"):
            blocks.append((section, [("bullets", cv["certifications"])]))
        elif section == "interests" and cv.get("interests"):
            blocks.append((section, [("text", ", ".join(cv["interests"]))]))
    return blocks


def _contact_line(c: dict) -> str:
    return " | ".join(x for x in (c.get("email"), c.get("phone"), c.get("location"), c.get("linkedin"),
                                  c.get("github"), c.get("website")) if x)


def render_cv_docx(cv: dict, path: Path) -> Path:
    lang = cv.get("language", "fr")
    titles = SECTION_TITLES.get(lang, SECTION_TITLES["fr"])
    highlight = cv.get("highlighted_skills", [])
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10)
    for s in doc.sections:
        s.top_margin = s.bottom_margin = Pt(36)
        s.left_margin = s.right_margin = Pt(42)
    c = cv.get("candidate", {})
    p = doc.add_paragraph()
    r = p.add_run(c.get("full_name") or "")
    r.bold, r.font.size, r.font.color.rgb = True, Pt(20), RGBColor.from_string(ACCENT_HEX)
    if cv.get("headline"):
        hp = doc.add_paragraph()
        hr = hp.add_run(cv["headline"])
        hr.font.size = Pt(11.5)
    cp = doc.add_paragraph()
    cr = cp.add_run(_contact_line(c))
    cr.font.size, cr.font.color.rgb = Pt(8.5), RGBColor(0x55, 0x55, 0x55)

    def add_rich(paragraph, text: str):
        pattern = "|".join(re.escape(s) for s in sorted(highlight, key=len, reverse=True)) if highlight else None
        if not pattern:
            paragraph.add_run(text)
            return
        pos = 0
        for m in re.finditer(rf"(?<!\w)({pattern})(?!\w)", text, flags=re.I):
            paragraph.add_run(text[pos:m.start()])
            paragraph.add_run(m.group(0)).bold = True
            pos = m.end()
        paragraph.add_run(text[pos:])

    for section, items in _cv_blocks(cv):
        h = doc.add_paragraph()
        hr = h.add_run(titles[section].upper())
        hr.bold, hr.font.size, hr.font.color.rgb = True, Pt(11.5), RGBColor.from_string(ACCENT_HEX)
        h.paragraph_format.space_before = Pt(8)
        for item in items:
            kind = item[0]
            if kind == "text":
                add_rich(doc.add_paragraph(), item[1])
            elif kind == "kv":
                kp = doc.add_paragraph()
                kp.add_run(f"{item[1]} : ").bold = True
                add_rich(kp, item[2])
                kp.paragraph_format.space_after = Pt(1)
            elif kind == "bullets":
                for b in item[1]:
                    doc.add_paragraph(b, style="List Bullet")
            elif kind == "entry":
                ep = doc.add_paragraph()
                ep.add_run(item[1]).bold = True
                ep.paragraph_format.space_after = Pt(0)
                if item[2]:
                    mr = ep.add_run(f"   {item[2]}")
                    mr.font.size, mr.font.color.rgb = Pt(8.5), RGBColor(0x66, 0x66, 0x66)
                for b in item[3]:
                    bp = doc.add_paragraph(style="List Bullet")
                    add_rich(bp, b)
                    bp.paragraph_format.space_after = Pt(0)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    return path


def render_cv_pdf(cv: dict, path: Path) -> Path:
    lang = cv.get("language", "fr")
    titles = SECTION_TITLES.get(lang, SECTION_TITLES["fr"])
    st = _styles()
    highlight = cv.get("highlighted_skills", [])
    c = cv.get("candidate", {})
    story = [Paragraph(escape(c.get("full_name") or ""), st["name"])]
    if cv.get("headline"):
        story.append(Paragraph(escape(cv["headline"]), st["headline"]))
    story += [Spacer(1, 2), Paragraph(escape(_contact_line(c)), st["contact"]), Spacer(1, 4)]
    for section, items in _cv_blocks(cv):
        story.append(Paragraph(titles[section].upper(), st["section"]))
        story.append(HRFlowable(width="100%", thickness=0.6, color=ACCENT, spaceAfter=3))
        for item in items:
            kind = item[0]
            if kind == "text":
                story.append(Paragraph(_bold_skills(item[1], highlight), st["body"]))
            elif kind == "kv":
                story.append(Paragraph(f"<b>{escape(item[1])}</b> : {_bold_skills(item[2], highlight)}", st["body"]))
            elif kind == "bullets":
                story.append(ListFlowable([ListItem(Paragraph(escape(b), st["body"]), leftIndent=10)
                                           for b in item[1]], bulletType="bullet", start="•", leftIndent=10))
            elif kind == "entry":
                story.append(Paragraph(escape(item[1]), st["item"]))
                if item[2]:
                    story.append(Paragraph(escape(item[2]), st["meta"]))
                if item[3]:
                    story.append(ListFlowable(
                        [ListItem(Paragraph(_bold_skills(b, highlight), st["body"]), leftIndent=10) for b in item[3]],
                        bulletType="bullet", start="•", leftIndent=10, bulletFontSize=7))
                story.append(Spacer(1, 3))
    path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                      bottomMargin=14 * mm, title=f"CV {c.get('full_name') or ''}",
                      author=c.get("full_name") or "SmartJob").build(story)
    return path


# ------------------------------------------------------------------ lettre
def _letter_header_lines(letter: dict) -> tuple[list[str], list[str], str]:
    s = letter.get("sender", {})
    sender = [x for x in (s.get("full_name"), s.get("location"), s.get("email"), s.get("phone")) if x]
    r = letter.get("recipient", {})
    recipient = [x for x in (r.get("company"), r.get("location")) if x]
    place_date = letter.get("place_date") or date.today().strftime("%d/%m/%Y")
    return sender, recipient, place_date


def render_letter_docx(letter: dict, path: Path) -> Path:
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    sender, recipient, place_date = _letter_header_lines(letter)
    for line in sender:
        doc.add_paragraph(line).paragraph_format.space_after = Pt(0)
    doc.add_paragraph()
    for line in recipient:
        rp = doc.add_paragraph(line)
        rp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        rp.paragraph_format.space_after = Pt(0)
    dp = doc.add_paragraph(place_date)
    dp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    doc.add_paragraph()
    sp = doc.add_paragraph()
    sp.add_run(letter.get("subject", "")).bold = True
    doc.add_paragraph(letter.get("salutation", ""))
    for para in letter.get("paragraphs", []):
        p = doc.add_paragraph(para)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    if letter.get("closing"):
        doc.add_paragraph(letter["closing"]).alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    doc.add_paragraph()
    doc.add_paragraph(letter.get("signature", ""))
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    return path


def render_letter_pdf(letter: dict, path: Path) -> Path:
    st = _styles()
    sender, recipient, place_date = _letter_header_lines(letter)
    story = [Paragraph(escape(l), st["body"]) for l in sender]
    story.append(Spacer(1, 10))
    story += [Paragraph(escape(l), st["right"]) for l in recipient]
    story += [Paragraph(escape(place_date), st["right"]), Spacer(1, 14)]
    story.append(Paragraph(escape(letter.get("subject", "")), st["bold"]))
    story += [Spacer(1, 10), Paragraph(escape(letter.get("salutation", "")), st["letter"])]
    story += [Paragraph(escape(p), st["letter"]) for p in letter.get("paragraphs", [])]
    if letter.get("closing"):
        story.append(Paragraph(escape(letter["closing"]), st["letter"]))
    story += [Spacer(1, 14), Paragraph(escape(letter.get("signature", "")), st["body"])]
    path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=20 * mm,
                      bottomMargin=20 * mm, title=letter.get("subject", "Lettre de motivation"),
                      author=(letter.get("sender") or {}).get("full_name") or "SmartJob").build(story)
    return path
