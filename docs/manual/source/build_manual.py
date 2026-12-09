"""Build the BMTC User & Administrator Manual PDF from one Markdown file.

    python docs/manual/source/build_manual.py      (writes docs/manual/BMTC_User_Administrator_Manual.pdf)

Source: docs/manual/BMTC_Manual_Source.md.  Diagrams: python docs/manual/source/diagrams.py.
Mini-markup (a small superset of Markdown):
  @part Title | Subtitle | item; item   part divider page
  # Title {#id}                         chapter, starts a new page ("Section N"); #~ Title = unnumbered
  ## / ### / ####                       section / subsection / minor heading
  | a | b |  (2nd row ---)              table; first cell may start with {w:3,5,2} for column widths
  > [!KIND] Title                       callout: KEY NOTE TIP WARN EX BACK DATA SEC FLAG
  @fig path | caption | width | maxh    figure (path relative to docs/manual)
  @small text                           small print
  \\pagebreak                            page break
  @ref(id)                              "Section N"
Inline: **bold**, *italic*, `code`, [text](https://...), x_{sub}, x^{sup}
"""
from __future__ import annotations

import glob
import os
import re
import sys


from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, Image, KeepTogether,
                                NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle, XPreformatted)
from reportlab.platypus.tableofcontents import TableOfContents

HERE = os.path.dirname(os.path.abspath(__file__))
MANUAL = os.path.dirname(HERE)
SOURCE = os.path.join(MANUAL, "BMTC_Manual_Source.md")
FIGS = MANUAL


OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(MANUAL, "BMTC_User_Administrator_Manual.pdf")

# ------------------------------------------------------------------ fonts
F = "/usr/share/fonts/truetype/"
pdfmetrics.registerFont(TTFont("Body", F + "freefont/FreeSerif.ttf"))
pdfmetrics.registerFont(TTFont("Body-Bold", F + "freefont/FreeSerifBold.ttf"))
pdfmetrics.registerFont(TTFont("Body-Italic", F + "freefont/FreeSerifItalic.ttf"))
pdfmetrics.registerFont(TTFont("Body-BoldItalic", F + "freefont/FreeSerifBoldItalic.ttf"))
pdfmetrics.registerFont(TTFont("Sans", F + "dejavu/DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("Sans-Bold", F + "dejavu/DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Mono", F + "dejavu/DejaVuSansMono.ttf"))
pdfmetrics.registerFont(TTFont("Mono-Bold", F + "dejavu/DejaVuSansMono-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Mono-Oblique", F + "dejavu/DejaVuSansMono-Oblique.ttf"))
pdfmetrics.registerFont(TTFont("Mono-BoldOblique", F + "dejavu/DejaVuSansMono-BoldOblique.ttf"))
for fam, n, b, i, bi in (("Body", "Body", "Body-Bold", "Body-Italic", "Body-BoldItalic"),
                         ("Sans", "Sans", "Sans-Bold", "Sans", "Sans-Bold"),
                         ("Mono", "Mono", "Mono-Bold", "Mono-Oblique", "Mono-BoldOblique")):
    addMapping(fam, 0, 0, n); addMapping(fam, 1, 0, b); addMapping(fam, 0, 1, i); addMapping(fam, 1, 1, bi)

# ------------------------------------------------------------------ palette & styles
INK = colors.HexColor("#1b2430")
ACCENT = colors.HexColor("#0b5d8f")
ACCENT2 = colors.HexColor("#c0631a")
MUTED = colors.HexColor("#5b6675")
RULE = colors.HexColor("#c9d3de")
CODEBG = colors.HexColor("#f4f6f9")
CODEBORDER = colors.HexColor("#d5dce4")
CALLOUT = {
    "KEY": ("Key idea", colors.HexColor("#0b5d8f"), colors.HexColor("#eaf3fa")),
    "NOTE": ("Note", colors.HexColor("#4a5a6a"), colors.HexColor("#f1f3f5")),
    "TIP": ("Tip", colors.HexColor("#1f7a4d"), colors.HexColor("#eaf6ef")),
    "WARN": ("Be careful", colors.HexColor("#b3471b"), colors.HexColor("#fcefe7")),
    "EX": ("Example", colors.HexColor("#8a6d00"), colors.HexColor("#fbf6e3")),
    "BACK": ("Behind the scenes", colors.HexColor("#6b3fa0"), colors.HexColor("#f3eefa")),
    "DATA": ("Real or synthetic?", colors.HexColor("#c0631a"), colors.HexColor("#fdf3e8")),
    "SEC": ("Permissions and security", colors.HexColor("#0b6e6e"), colors.HexColor("#e8f5f5")),
    "FLAG": ("Known limitation", colors.HexColor("#a52a2a"), colors.HexColor("#fbeaea")),
}

PAGE_W, PAGE_H = A4
LM, RM, TM, BM = 12.5 * mm, 12.5 * mm, 14.5 * mm, 12.5 * mm
FRAME_W = PAGE_W - LM - RM

body = ParagraphStyle("body", fontName="Sans", fontSize=8.9, leading=12.2, alignment=TA_LEFT,
                      textColor=INK, spaceAfter=6)
small = ParagraphStyle("small", parent=body, fontSize=8.7, leading=10.9, spaceAfter=3)
tiny = ParagraphStyle("tiny", parent=body, fontSize=6.9, leading=8.2, spaceAfter=2, alignment=TA_LEFT)
cell = ParagraphStyle("cell", fontName="Sans", fontSize=8.0, leading=10.0, textColor=INK, alignment=TA_LEFT)
cellh = ParagraphStyle("cellh", parent=cell, fontName="Sans-Bold", fontSize=7.6, leading=9.2, textColor=colors.white)
bullet = ParagraphStyle("bullet", parent=body, leftIndent=14, bulletIndent=3, spaceAfter=3, alignment=TA_LEFT)
bullet2 = ParagraphStyle("bullet2", parent=bullet, leftIndent=28, bulletIndent=17)
h1 = ParagraphStyle("h1", fontName="Sans-Bold", fontSize=16.5, leading=20, textColor=INK, spaceAfter=4)
h2 = ParagraphStyle("h2", fontName="Sans-Bold", fontSize=11.8, leading=14.5, textColor=ACCENT, spaceBefore=8,
                    spaceAfter=6, keepWithNext=1)
h3 = ParagraphStyle("h3", fontName="Sans-Bold", fontSize=9.8, leading=12, textColor=INK, spaceBefore=6,
                    spaceAfter=4, keepWithNext=1)
h4 = ParagraphStyle("h4", fontName="Sans-Bold", fontSize=9.2, leading=11.5, textColor=MUTED, spaceBefore=5,
                    spaceAfter=3, keepWithNext=1)
caption = ParagraphStyle("caption", fontName="Body-Italic", fontSize=9, leading=10.2, textColor=MUTED,
                         alignment=TA_CENTER, spaceBefore=3, spaceAfter=10)
code_style = ParagraphStyle("code", fontName="Mono", fontSize=6.9, leading=8.4, textColor=INK,
                            backColor=CODEBG, borderColor=CODEBORDER, borderWidth=0.5, borderPadding=(5, 6, 5, 6),
                            leftIndent=6, rightIndent=6, spaceBefore=6, spaceAfter=10)
call_title = ParagraphStyle("calltitle", fontName="Sans-Bold", fontSize=8.8, leading=11, spaceAfter=2)
call_body = ParagraphStyle("callbody", parent=body, fontSize=8.6, leading=11.6, spaceAfter=3, alignment=TA_LEFT)
call_bullet = ParagraphStyle("callbullet", parent=call_body, leftIndent=12, bulletIndent=2)
toc_styles = [
    ParagraphStyle("toc0", fontName="Sans-Bold", fontSize=10, leading=13, spaceBefore=6, textColor=ACCENT),
    ParagraphStyle("toc1", fontName="Sans", fontSize=9.2, leading=12.4, leftIndent=0, spaceBefore=1.5),
    ParagraphStyle("toc2", fontName="Sans", fontSize=8, leading=10, leftIndent=18),
]

CODE_CHARS = 124

# ------------------------------------------------------------------ inline markup
def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


REFS: dict[str, str] = {}


def inline(text: str) -> str:
    text = re.sub(r"@ref\(([\w-]+)\)", lambda m: REFS.get(m.group(1), "??" + m.group(1)), text)
    slots: list[str] = []

    def keep(html: str) -> str:
        slots.append(html)
        return f"\x00{len(slots) - 1}\x00"


    text = re.sub(r"`([^`]+)`", lambda m: keep(
        f'<font name="Mono" size="0.86em" color="#7a2d12">{esc(m.group(1))}</font>'), text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", lambda m: keep(
        f'<link href="{esc(m.group(2))}"><font color="#0b5d8f">{esc(m.group(1))}</font></link>'), text)
    text = esc(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<![\s*])\*(?![\w*])", r"<i>\1</i>", text)
    text = re.sub(r"_\{([^}]*)\}", r"<sub>\1</sub>", text)
    text = re.sub(r"\^\{([^}]*)\}", r"<super>\1</super>", text)
    text = re.sub(r"\x00(\d+)\x00", lambda m: slots[int(m.group(1))], text)
    return text.replace("--&gt;", "→")


def fix_size(html: str, size: float) -> str:
    return html.replace('size="0.86em"', f'size="{size * 0.88:.1f}"')


def P(text: str, style=body) -> Paragraph:
    return Paragraph(fix_size(inline(text), style.fontSize), style)


# ------------------------------------------------------------------ code highlighting
SQL_KW = r"\b(SELECT|FROM|WHERE|JOIN|LEFT|INNER|CROSS|ON|AND|OR|NOT|IN|IS|NULL|AS|GROUP|BY|ORDER|HAVING|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|VIEW|OR REPLACE|PROCEDURE|FUNCTION|TRIGGER|BEFORE|AFTER|FOR|EACH|ROW|BEGIN|END|IF|THEN|ELSE|ELSEIF|DECLARE|RETURN|RETURNS|CALL|START|TRANSACTION|COMMIT|ROLLBACK|SIGNAL|SQLSTATE|EXISTS|PRIMARY|KEY|FOREIGN|REFERENCES|UNIQUE|CHECK|CONSTRAINT|INDEX|DEFAULT|GENERATED|ALWAYS|STORED|CASE|WHEN|DISTINCT|LIMIT|BETWEEN|WHILE|DO|HANDLER|EXIT|RESIGNAL|DUPLICATE|IGNORE|ENGINE|OVER|PARTITION|ROWS|PRECEDING|CURRENT|RANK|USING|UNION|ALL|ENUM|DESC|ASC|READS|MODIFIES|SQL|DATA|DETERMINISTIC|DELIMITER|CASCADE|LIKE)\b"
PY_KW = r"\b(def|class|return|import|from|as|if|elif|else|for|while|in|not|and|or|is|with|try|except|finally|raise|yield|lambda|None|True|False|async|await|const|let|function|export|interface|type|new|throw|catch|default)\b"


def highlight(line: str, lang: str) -> str:
    comment = None
    if lang == "sql":
        i = line.find("--")
        if i >= 0:
            line, comment = line[:i], line[i:]
    elif lang in ("python", "bash", "yaml", "text"):
        m = re.search(r"(^|\s)#", line) if lang != "text" else None
        if m:
            i = m.start() + len(m.group(1))
            line, comment = line[:i], line[i:]
    elif lang in ("ts", "js", "tsx"):
        i = line.find("//")
        if i >= 0 and not line[:i].rstrip().endswith(":"):
            line, comment = line[:i], line[i:]
    out = esc(line)
    if lang == "sql":
        out = re.sub(SQL_KW, r'<font name="Mono-Bold" color="#0b4f7a">\1</font>', out)
    elif lang in ("python", "ts", "js", "tsx"):
        out = re.sub(PY_KW, r'<font name="Mono-Bold" color="#0b4f7a">\1</font>', out)
    if comment is not None:
        out += f'<font name="Mono-Oblique" color="#6b7785">{esc(comment)}</font>'
    return out


def wrap_code(lines: list[str]) -> list[str]:
    out = []
    for ln in lines:
        ln = ln.rstrip("\n").replace("\t", "    ")
        while len(ln) > CODE_CHARS:
            cut = ln.rfind(" ", 40, CODE_CHARS)
            cut = cut if cut > 0 else CODE_CHARS
            out.append(ln[:cut])
            ln = "      " + ln[cut:].lstrip()
        out.append(ln)
    return out


def code_block(lines: list[str], lang: str):
    lines = wrap_code(lines)
    html = "\n".join(highlight(l, lang) for l in lines)
    return XPreformatted(html, code_style)


# ------------------------------------------------------------------ tables
def make_table(rows: list[list[str]]):
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    spec = re.match(r"\s*\{w:([\d.,]+)\}\s*", rows[0][0])
    if spec:
        rows[0][0] = rows[0][0][spec.end():]
    lens = []
    for c in range(ncol):
        L = [len(re.sub(r"[`*]", "", r[c])) for r in rows]
        lens.append(min(max(max(L), 4), 60) ** 0.85 + 4)
    if spec:
        lens = [float(x) for x in spec.group(1).split(",")]
    tot = sum(lens)
    widths = [FRAME_W * l / tot for l in lens]
    small_cell = ParagraphStyle("c2", parent=cell, fontSize=7.4 if ncol >= 5 else 8.0,
                                leading=9.2 if ncol >= 5 else 10.0)
    data = []
    for i, r in enumerate(rows):
        st = cellh if i == 0 else small_cell
        data.append([Paragraph(fix_size(inline(x.strip()), st.fontSize), st) for x in r])
    t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), ACCENT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, RULE),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 1.9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.9),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.2),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f5f8fb")))
    t.setStyle(TableStyle(style))
    return [Spacer(1, 2), t, Spacer(1, 6)]


# ------------------------------------------------------------------ callouts
def callout(kind: str, title: str, lines: list[str]):
    label, fg, bg = CALLOUT[kind]
    head = label + (f" — {title}" if title else "")
    ts = ParagraphStyle("ct", parent=call_title, textColor=fg)
    content = [Paragraph(fix_size(inline(head), 8.8), ts)]
    para: list[str] = []
    in_code = False
    code: list[str] = []

    def flush():
        if para:
            content.append(P(" ".join(para), call_body))
            para.clear()

    for ln in lines:
        if ln.strip().startswith("```"):
            if in_code:
                cs = ParagraphStyle("cc", parent=code_style, backColor=colors.white, spaceBefore=2, spaceAfter=4,
                                    leftIndent=4, rightIndent=4)
                content.append(XPreformatted("\n".join(esc(c) for c in wrap_code(code)), cs))
                code.clear()
                in_code = False
            else:
                flush()
                in_code = True
            continue
        if in_code:
            code.append(ln)
            continue
        if not ln.strip():
            flush()
        elif re.match(r"^\s*[-*] ", ln):
            flush()
            content.append(Paragraph(fix_size(inline(re.sub(r"^\s*[-*] ", "", ln)), 10), call_bullet,
                                     bulletText="•"))
        elif re.match(r"^\s*\d+\. ", ln):
            flush()
            m = re.match(r"^\s*(\d+)\. (.*)", ln)
            content.append(Paragraph(fix_size(inline(m.group(2)), 10), call_bullet, bulletText=m.group(1) + "."))
        else:
            para.append(ln.strip())
    flush()
    t = Table([[content]], colWidths=[FRAME_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 3, fg),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return [Spacer(1, 4), t, Spacer(1, 8)]


# ------------------------------------------------------------------ heading flowables
class ChapterHead(Flowable):
    def __init__(self, label: str, title: str, key: str):
        super().__init__()
        self.label, self.title, self.key = label, title, key
        self.para = Paragraph(esc(title), h1)

    def wrap(self, aw, ah):
        w, h = self.para.wrap(aw, ah)
        self.h = h + 40
        return aw, self.h

    def draw(self):
        c = self.canv
        c.setFillColor(ACCENT)
        c.rect(0, self.h - 6, 46, 6, stroke=0, fill=1)
        c.setFont("Sans-Bold", 10.5)
        c.setFillColor(ACCENT2)
        c.drawString(0, self.h - 21, self.label.upper())
        self.para.drawOn(c, 0, 12)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.8)
        c.line(0, 6, FRAME_W, 6)


class PartPage(Flowable):
    def __init__(self, label, title, subtitle, items):
        super().__init__()
        self.label, self.title, self.subtitle, self.items = label, title, subtitle, items

    def wrap(self, aw, ah):
        return aw, ah - 1

    def draw(self):
        c = self.canv
        top = PAGE_H - TM - BM - 30
        c.setFillColor(ACCENT)
        c.rect(-LM, top - 250, PAGE_W, 250, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#ffd9b8"))
        c.setFont("Sans-Bold", 13)
        c.drawString(0, top - 70, self.label.upper())
        c.setFillColor(colors.white)
        c.setFont("Sans-Bold", 28)
        y = top - 112
        for line in split_text(self.title, "Sans-Bold", 28, FRAME_W):
            c.drawString(0, y, line)
            y -= 32
        c.setFont("Body-Italic", 13.5)
        y -= 8
        for line in split_text(self.subtitle, "Body-Italic", 13.5, FRAME_W):
            c.drawString(0, y, line)
            y -= 18
        c.setFillColor(INK)
        c.setFont("Sans-Bold", 11)
        y = top - 300
        c.drawString(0, y, "In this part")
        y -= 20
        for it in self.items:
            c.setFont("Body", 12)
            c.setFillColor(ACCENT2)
            c.drawString(0, y, "▸")
            c.setFillColor(INK)
            c.drawString(14, y, it)
            y -= 19


def split_text(text, font, size, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if pdfmetrics.stringWidth(t, font, size) > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


class Heading(Paragraph):
    def __init__(self, text, style, level, key, toc_text):
        super().__init__(text, style)
        self.level, self.key, self.toc_text = level, key, toc_text


class Mark(Flowable):
    """Zero-size marker carrying TOC/outline info (used for parts and chapters)."""
    def __init__(self, level, text, key, chapter=None, notoc=False):
        super().__init__()
        self.level, self.toc_text, self.key, self.chapter, self.notoc = level, text, key, chapter, notoc

    def wrap(self, aw, ah):
        return 0, 0

    def draw(self):
        pass


# ------------------------------------------------------------------ document
class Book(BaseDocTemplate):
    def __init__(self, fn):
        super().__init__(fn, pagesize=A4, leftMargin=LM, rightMargin=RM, topMargin=TM, bottomMargin=BM,
                         title="BMTC TTMC Transport Management System — User & Administrator Manual",
                         author="bmtc-transport-mgmt project",
                         subject="How to use the passenger website and the administrator website")
        frame = Frame(LM, BM, FRAME_W, PAGE_H - TM - BM, id="f", leftPadding=0, rightPadding=0, topPadding=0,
                      bottomPadding=0)
        self.addPageTemplates([
            PageTemplate("title", [frame], onPage=draw_title),
            PageTemplate("plain", [frame]),
            PageTemplate("body", [frame], onPageEnd=draw_decor),
        ])
        self.chapter = ""
        self.seq = 0

    def afterFlowable(self, f):
        if isinstance(f, Mark):
            if f.chapter:
                self.chapter = f.chapter
            self.canv.bookmarkPage(f.key)
            self.canv.addOutlineEntry(f.toc_text, f.key, level=max(0, f.level - 1), closed=False)
            if not f.notoc:
                self.notify("TOCEntry", (f.level, f.toc_text, self.page, f.key))
        elif isinstance(f, Heading):
            self.canv.bookmarkPage(f.key)
            self.canv.addOutlineEntry(f.toc_text, f.key, level=max(0, f.level - 1), closed=True)
            if f.level <= 1:
                self.notify("TOCEntry", (f.level, f.toc_text, self.page, f.key))


def draw_decor(canv, doc):
    canv.saveState()
    canv.setStrokeColor(RULE)
    canv.setLineWidth(0.5)
    canv.line(LM, PAGE_H - TM + 9, PAGE_W - RM, PAGE_H - TM + 9)
    canv.setFont("Sans", 7.6)
    canv.setFillColor(MUTED)
    canv.drawString(LM, PAGE_H - TM + 13, "BMTC TTMC Transport Management System · User & Administrator Manual")
    left_w = canv.stringWidth("BMTC TTMC Transport Management System · User & Administrator Manual", canv._fontname, canv._fontsize)
    room = PAGE_W - LM - RM - left_w - 18
    ch = doc.chapter
    while ch and canv.stringWidth(ch, canv._fontname, canv._fontsize) > room:
        ch = ch[:-2].rstrip() + "…"
    canv.drawRightString(PAGE_W - RM, PAGE_H - TM + 13, ch)
    canv.line(LM, BM - 9, PAGE_W - RM, BM - 9)
    canv.setFont("Sans-Bold", 8.5)
    canv.setFillColor(INK)
    canv.drawCentredString(PAGE_W / 2, BM - 21, str(doc.page))
    canv.restoreState()


def draw_title(canv, doc):
    c = canv
    c.saveState()
    c.setFillColor(colors.HexColor("#1b5e20"))
    c.rect(0, PAGE_H * 0.42, PAGE_W, PAGE_H * 0.58, stroke=0, fill=1)
    c.setFillColor(ACCENT2)
    c.rect(0, PAGE_H * 0.42 - 8, PAGE_W, 8, stroke=0, fill=1)
    import math
    c.setLineWidth(2.2)
    for k, col in enumerate(["#66bb6a", "#a5d6a7", "#f0a35e", "#81d4fa"]):
        c.setStrokeColor(colors.HexColor(col))
        p = c.beginPath()
        y0 = PAGE_H * 0.86 - k * 22
        p.moveTo(PAGE_W * 0.52, y0)
        for i in range(1, 60):
            x = PAGE_W * 0.52 + i * 5
            p.lineTo(x, y0 + 12 * math.sin(i / 7 + k) - i * 0.6 * (k - 1.5))
        c.drawPath(p, stroke=1, fill=0)
        c.setFillColor(colors.white)
        c.circle(PAGE_W * 0.52, y0, 3.2, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#ffd9b8"))
    c.setFont("Sans-Bold", 11)
    c.drawString(LM, PAGE_H - 70 * mm, "OPERATING MANUAL · PASSENGERS AND ADMINISTRATORS")
    c.setFillColor(colors.white)
    c.setFont("Sans-Bold", 29)
    c.drawString(LM, PAGE_H - 88 * mm, "BMTC TTMC Transport")
    c.drawString(LM, PAGE_H - 101 * mm, "Management System")
    c.setFont("Sans-Bold", 21)
    c.drawString(LM, PAGE_H - 115 * mm, "User & Administrator Manual")
    c.setFont("Body-Italic", 13.5)
    c.drawString(LM, PAGE_H - 129 * mm, "How to use every page of the passenger website and the administrator")
    c.drawString(LM, PAGE_H - 135 * mm, "website, in plain language, with annotated screenshots of the real application.")
    c.setFillColor(INK)
    y = PAGE_H * 0.42 - 34 * mm
    rows = [("Application", "Banashankari TTMC buses (passenger site) · TTMC fleet administration (admin site)"),
            ("Covers", "8 passenger pages · 12 administrator pages · ML forecasts and bus allocation"),
            ("Screenshots", "Captured from the application running locally on synthetic data, December 2026"),
            ("Repository", "siddharthcgowda/bmtc-transport-mgmt"),
            ("Edition", "December 2026")]
    for k, v in rows:
        c.setFont("Sans-Bold", 10.5)
        c.drawString(LM, y, k)
        c.setFont("Sans", 10)
        c.drawString(LM + 30 * mm, y, v)
        y -= 7.5 * mm
    c.setFont("Body-Italic", 9)
    c.setFillColor(MUTED)
    c.drawString(LM, 24 * mm, "An academic project, not an official BMTC service. Routes, stops and timetables are reference data derived from the")
    c.drawString(LM, 19.5 * mm, "ODbL-licensed bmtc-gtfs dataset; fleet, trips, crowding, demand, complaints and fares are synthetic (generated) data.")
    c.restoreState()


# ------------------------------------------------------------------ parsing
def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def prescan(files):
    chap, app = 0, 0
    for fn in files:
        for ln in open(fn, encoding="utf-8"):
            m = re.match(r"^#([!~]?) (.+?)(?:\s*\{#([\w-]+)\})?\s*$", ln)
            if m and m.group(1) != "~":
                if m.group(1):
                    app += 1
                    label = f"Appendix {chr(64 + app)}"
                else:
                    chap += 1
                    label = f"Section {chap}"
                if m.group(3):
                    REFS[m.group(3)] = label


def parse(files):
    story = []
    chap, app, part = 0, 0, 0
    sec = sub = fig = 0
    numlabel = ""
    for fn in files:
        lines = open(fn, encoding="utf-8").read().split("\n")
        i = 0
        para: list[str] = []

        def flush():
            if para:
                story.append(P(" ".join(s.strip() for s in para)))
                para.clear()

        while i < len(lines):
            ln = lines[i]
            s = ln.strip()
            if s.startswith("<!--"):
                while "-->" not in lines[i]:
                    i += 1
                i += 1
                continue
            if s.startswith("```"):
                flush()
                lang = s[3:].strip() or "text"
                j = i + 1
                block = []
                while not lines[j].strip().startswith("```"):
                    block.append(lines[j])
                    j += 1
                story.append(code_block(block, lang))
                i = j + 1
                continue
            if s.startswith("@part "):
                flush()
                part += 1
                body_ = s[6:]
                title, subtitle, items = [x.strip() for x in (body_.split("|") + ["", ""])[:3]]
                roman = "ABCDEFGH"[part - 1]
                label = f"Part {roman}"
                if title.startswith("Part "):
                    label, title, subtitle = title, subtitle, ""
                elif title == "Appendices":
                    label = "Appendices"
                toc_t = title if label == title else f"{label} — {title}"
                story += [NextPageTemplate("plain"), PageBreak(),
                          Mark(0, toc_t, f"part{part}"),
                          PartPage(label, title, subtitle, [x.strip() for x in items.split(";") if x.strip()]),
                          NextPageTemplate("body")]
                i += 1
                continue
            m = re.match(r"^(#{1,4})([!~]?) (.+?)(?:\s*\{#([\w-]+)\})?\s*$", ln)
            if m:
                flush()
                level = len(m.group(1))
                title = m.group(3)
                if level == 1:
                    if m.group(2) == "~":
                        label = "About this manual"
                        numlabel = "0"
                    elif m.group(2):
                        app += 1
                        label = f"Appendix {chr(64 + app)}"
                        numlabel = chr(64 + app)
                    else:
                        chap += 1
                        label = f"Section {chap}"
                        numlabel = str(chap)
                    sec = sub = fig = 0
                    key = f"ch-{numlabel}"
                    pre = [Mark(0, "Front matter", key + "-front", notoc=True)] if m.group(2) == "~" else []
                    brk = [NextPageTemplate("body"), PageBreak()]
                    story += brk + pre + [
                              Mark(1, title if m.group(2) == "~" else f"{label}  {title}", key, chapter=f"{label} · {title}"),
                              ChapterHead(label, title, key), Spacer(1, 10)]
                elif level == 2:
                    sec += 1
                    sub = 0
                    num = f"{numlabel}.{sec}"
                    story.append(CondPageBreak(60))
                    story.append(Heading(f'<font color="#c0631a">{num}</font>&nbsp;&nbsp;{fix_size(inline(title), h2.fontSize)}', h2, 2,
                                         f"s-{num}", f"{num}  {re.sub(r'[`*]', '', title)}"))
                elif level == 3:
                    sub += 1
                    num = f"{numlabel}.{sec}.{sub}"
                    story.append(CondPageBreak(300))
                    story.append(Heading(f'{num}&nbsp;&nbsp;{fix_size(inline(title), h3.fontSize)}', h3, 3, f"s-{num}",
                                         f"{num}  {re.sub(r'[`*]', '', title)}"))
                else:
                    story.append(P(title, h4))
                i += 1
                continue
            if s.startswith("@small "):
                flush()
                story.append(P(s[7:], tiny))
                i += 1
                continue
            if s.startswith("@fig "):
                flush()
                parts = [x.strip() for x in s[5:].split("|")]
                path = os.path.join(FIGS, parts[0]) if not os.path.isabs(parts[0]) else parts[0]
                cap = parts[1] if len(parts) > 1 else ""
                frac = float(parts[2]) if len(parts) > 2 and parts[2] else 0.95
                fig += 1
                from reportlab.lib.utils import ImageReader
                iw, ih = ImageReader(path).getSize()
                w = FRAME_W * frac
                h = w * ih / iw
                maxh = (PAGE_H - TM - BM) * (float(parts[3]) if len(parts) > 3 and parts[3] else 0.72)
                if h > maxh:
                    w, h = w * maxh / h, maxh
                img = Image(path, width=w, height=h)
                block = [Spacer(1, 4), img, P(f"**Figure {numlabel}.{fig}** — {cap}", caption)]
                if story and isinstance(story[-1], Heading):        # keep a heading with its figure
                    block = [story.pop()] + block
                story.append(KeepTogether(block))
                i += 1
                continue
            if s == "\\pagebreak":
                flush()
                story.append(PageBreak())
                i += 1
                continue
            if s.startswith("|"):
                flush()
                rows = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    r = lines[i].strip().strip("|")
                    cells = [c.replace("\\|", "|") for c in re.split(r"(?<!\\)\|", r)]
                    if not all(re.match(r"^\s*:?-{2,}:?\s*$", c) for c in cells):
                        rows.append(cells)
                    i += 1
                story += make_table(rows)
                continue
            if s.startswith("> [!"):
                flush()
                m = re.match(r"^> \[!(\w+)\]\s*(.*)$", s)
                kind, title = m.group(1), m.group(2)
                body_lines = []
                i += 1
                while i < len(lines) and lines[i].startswith(">"):
                    body_lines.append(lines[i][2:] if lines[i].startswith("> ") else lines[i][1:])
                    i += 1
                story += callout(kind, title, body_lines)
                continue
            mb = re.match(r"^(\s*)[-*] (.*)$", ln)
            mn = re.match(r"^(\s*)(\d+)\. (.*)$", ln)
            if mb or mn:
                flush()
                indent = len((mb or mn).group(1))
                text = mb.group(2) if mb else mn.group(3)
                i += 1
                while i < len(lines) and lines[i].strip() and not re.match(r"^\s*([-*]|\d+\.) ", lines[i]) \
                        and lines[i].startswith("  ") and not lines[i].strip().startswith(("```", "|", ">", "@")):
                    text += " " + lines[i].strip()
                    i += 1
                st = bullet2 if indent >= 2 else bullet
                story.append(Paragraph(fix_size(inline(text), st.fontSize), st,
                                       bulletText=("•" if indent < 2 else "–") if mb else mn.group(2) + "."))
                continue
            if not s:
                flush()
                i += 1
                continue
            para.append(ln)
            i += 1
        flush()
    return story


def build():
    files = [SOURCE]
    prescan(files)
    toc = TableOfContents()
    toc.levelStyles = toc_styles
    toc.dotsMinLevel = 1
    story = [NextPageTemplate("plain"), PageBreak(), Paragraph("Contents", h1), Spacer(1, 10), toc]
    story += parse(files)
    doc = Book(OUT)
    doc.multiBuild(story, maxPasses=6)
    print("wrote", OUT, doc.page, "pages")


if __name__ == "__main__":
    build()
