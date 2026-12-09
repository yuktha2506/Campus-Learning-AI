import io
import os
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate

TITLE = "End-semester question paper"
FILENAME = "end-semester-question-paper.pdf"
INK = colors.HexColor("#23213b")
ACCENT = colors.HexColor("#5430c6")
MUTED = colors.HexColor("#595770")
TINT = colors.HexColor("#f0ebfb")
DASHES = str.maketrans("\u2010\u2011\u2012\u2013\u2014", "-----")


def register_fonts():
    windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    dejavu = Path("/usr/share/fonts/truetype/dejavu")
    pairs = [(windows / "arial.ttf", windows / "arialbd.ttf"),
             (dejavu / "DejaVuSans.ttf", dejavu / "DejaVuSans-Bold.ttf")]
    for regular, bold in pairs:
        if regular.is_file() and bold.is_file():
            pdfmetrics.registerFont(TTFont("ExamText", str(regular)))
            pdfmetrics.registerFont(TTFont("ExamBold", str(bold)))
            fallback = windows / "ARIALUNI.ttf"
            if fallback.is_file():
                pdfmetrics.registerFont(TTFont("ExamUnicode", str(fallback)))
                return "ExamText", "ExamBold", "ExamUnicode"
            return "ExamText", "ExamBold", None
    return "Helvetica", "Helvetica-Bold", None


REGULAR, BOLD, FALLBACK = register_fonts()


def safe_text(value, font):
    value = value.translate(DASHES)
    if not FALLBACK:
        return escape(value)
    main_glyphs = pdfmetrics.getFont(font).face.charToGlyph
    fallback_glyphs = pdfmetrics.getFont(FALLBACK).face.charToGlyph
    chunks = []
    start = 0
    for index, char in enumerate(value):
        if ord(char) not in main_glyphs and ord(char) in fallback_glyphs:
            chunks.append(escape(value[start:index]))
            chunks.append(f'<font name="{FALLBACK}">{escape(char)}</font>')
            start = index + 1
    chunks.append(escape(value[start:]))
    return "".join(chunks)


def add_footer(canvas, document):
    canvas.saveState()
    canvas.setFont(REGULAR, 9)
    canvas.setFillColor(MUTED)
    canvas.drawString(document.leftMargin, 29, "Campus Learning AI  /  Exam Paper Predictor")
    canvas.drawRightString(A4[0] - document.rightMargin, 29, f"Page {document.page}")
    canvas.restoreState()


def render_exam_pdf(paper):
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4, topMargin=45, bottomMargin=48, leftMargin=47, rightMargin=47,
        title=TITLE, author="Campus Learning AI",
    )
    title = ParagraphStyle("Title", fontName=BOLD, fontSize=23, leading=28, textColor=INK, spaceAfter=6)
    label = ParagraphStyle("Label", fontName=BOLD, fontSize=10, leading=13, textColor=ACCENT, spaceAfter=4)
    section = ParagraphStyle("Chapter", parent=label, fontSize=12, leading=16, backColor=TINT,
                             borderPadding=6, spaceBefore=8, spaceAfter=9)
    body = ParagraphStyle("Body", fontName=REGULAR, fontSize=10.5, leading=15, textColor=INK, spaceAfter=7)
    question = ParagraphStyle("Question", parent=body, leftIndent=26, firstLineIndent=-26)
    choice = ParagraphStyle("Choice", parent=label, alignment=1, spaceBefore=1, spaceAfter=5)

    blocks = [
        Paragraph("PRACTICE PAPER", label), Paragraph(TITLE, title),
        Paragraph(f"Total marks: {paper['total_marks']}", label),
        Paragraph("For every chapter, answer both questions in Option A or both questions in Option B.", body),
    ]
    for chapter in paper["chapters"]:
        chapter_title = safe_text(chapter["title"], BOLD)
        contents = [Paragraph(f"{chapter_title} &nbsp;·&nbsp; {chapter['marks']} marks", section)]
        for offset, option in ((0, "Option A"), (2, "Option B")):
            if offset:
                contents.append(Paragraph("OR", choice))
            contents.append(Paragraph(option, label))
            for item in chapter["questions"][offset:offset + 2]:
                suffix = "mark" if item["marks"] == 1 else "marks"
                prompt = safe_text(item["text"], REGULAR)
                contents.append(Paragraph(f"{item['number']}. {prompt} [{item['marks']} {suffix}]", question))
        blocks.append(KeepTogether(contents))

    document.build(blocks, onFirstPage=add_footer, onLaterPages=add_footer)
    return buffer.getvalue()
