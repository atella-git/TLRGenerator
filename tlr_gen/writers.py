"""Render report blocks to RTF (hand-written), DOCX (python-docx) or PDF (reportlab)."""
from __future__ import annotations

from xml.sax.saxutils import escape

from .generator import Block

TEXT_WIDTH_TWIPS = 9360


def _rtf(text: str) -> str:
    out = []
    for ch in text:
        if ch in "\\{}":
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\line ")
        elif ord(ch) < 128:
            out.append(ch)
        else:
            data = ch.encode("utf-16-le")
            for i in range(0, len(data), 2):
                unit = int.from_bytes(data[i : i + 2], "little")
                out.append(f"\\u{unit - 65536 if unit > 32767 else unit}?")
    return "".join(out)


def _rtf_table(rows: list[list[str]]) -> str:
    ncols = max(len(r) for r in rows)
    if ncols > 2:
        first = TEXT_WIDTH_TWIPS * 3 // 10
        widths = [first] + [(TEXT_WIDTH_TWIPS - first) // (ncols - 1)] * (ncols - 1)
    else:
        widths = [TEXT_WIDTH_TWIPS // ncols] * ncols
    border = "\\brdrs\\brdrw5"
    cells, pos = "", 0
    for w in widths:
        pos += w
        cells += f"\\clbrdrt{border}\\clbrdrl{border}\\clbrdrb{border}\\clbrdrr{border}\\cellx{pos}"
    out = []
    for i, row in enumerate(rows):
        row = row + [""] * (ncols - len(row))
        head = "\\trhdr" if i == 0 else ""
        bold = "\\b " if i == 0 else ""
        align = "\\qc " if i == 0 else ""
        body = "".join(f"\\pard\\intbl{align}\\f0\\fs16 {bold}{_rtf(c)}\\b0\\cell" for c in row)
        out.append(f"\\trowd\\trgaph60{head}{cells}{body}\\row\n")
    return "".join(out) + "\\pard\\sa120\\par\n"


def write_rtf(blocks: list[Block], path: str) -> None:
    parts = [
        "{\\rtf1\\ansi\\ansicpg1252\\deff0{\\fonttbl{\\f0\\fswiss Arial;}{\\f1\\fmodern Courier New;}}\n"
        "\\paperw12240\\paperh15840\\margl1440\\margr1440\\margt1440\\margb1440\n"
        "{\\footer\\pard\\qc\\f0\\fs18 Page \\chpgn\\par}\n"
    ]
    for b in blocks:
        if b.kind == "title":
            parts.append(f"\\pard\\qc\\sb3000\\sa400\\f0\\b\\fs40 {_rtf(b.text)}\\b0\\par\n")
        elif b.kind == "h1":
            parts.append(f"\\pard\\keepn\\sb360\\sa120\\f0\\b\\fs28 {_rtf(b.text)}\\b0\\par\n")
        elif b.kind == "p":
            parts.append(f"\\pard\\sa160\\qj\\f0\\fs22 {_rtf(b.text)}\\par\n")
        elif b.kind == "caption":
            parts.append(f"\\pard\\keepn\\sb200\\sa80\\f0\\b\\fs20 {_rtf(b.text)}\\b0\\par\n")
        elif b.kind == "table" and b.rows:
            parts.append(_rtf_table(b.rows))
        elif b.kind == "pre":
            parts.append(f"\\pard\\sa120\\f1\\fs14 {_rtf(b.text)}\\par\n")
        elif b.kind == "pagebreak":
            parts.append("\\page\n")
    parts.append("}")
    with open(path, "w", encoding="ascii") as fh:
        fh.write("".join(parts))


def write_docx(blocks: list[Block], path: str) -> None:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    doc = Document()
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].font.size = Pt(11)

    footer = doc.sections[0].footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("Page ")
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    footer._p.append(fld)

    for b in blocks:
        if b.kind == "title":
            for _ in range(6):
                doc.add_paragraph()
            doc.add_paragraph(b.text, style="Title").alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif b.kind == "h1":
            doc.add_heading(b.text, level=1)
        elif b.kind == "p":
            doc.add_paragraph(b.text).alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        elif b.kind == "caption":
            para = doc.add_paragraph()
            para.paragraph_format.keep_with_next = True
            para.add_run(b.text).bold = True
        elif b.kind == "table" and b.rows:
            ncols = max(len(r) for r in b.rows)
            table = doc.add_table(rows=len(b.rows), cols=ncols)
            table.style = "Table Grid"
            for i, row in enumerate(b.rows):
                for j in range(ncols):
                    cell = table.cell(i, j)
                    run = cell.paragraphs[0].add_run(row[j] if j < len(row) else "")
                    run.font.size = Pt(8)
                    run.bold = i == 0
                    cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER if i == 0 else WD_ALIGN_PARAGRAPH.LEFT
            header = table.rows[0]._tr.get_or_add_trPr()
            header.append(OxmlElement("w:tblHeader"))
            doc.add_paragraph()
        elif b.kind == "pre":
            run = doc.add_paragraph().add_run(b.text)
            run.font.name = "Courier New"
            run.font.size = Pt(7)
        elif b.kind == "pagebreak":
            doc.add_page_break()
    doc.save(path)


def write_pdf(blocks: list[Block], path: str) -> None:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle

    ss = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle("t", parent=ss["Title"], fontSize=22, alignment=TA_CENTER, spaceBefore=150, spaceAfter=24),
        "h1": ss["Heading1"],
        "p": ParagraphStyle("p", parent=ss["BodyText"], alignment=TA_JUSTIFY, spaceAfter=8),
        "caption": ParagraphStyle("c", parent=ss["Heading4"], spaceBefore=10, keepWithNext=True),
        "cell": ParagraphStyle("cell", parent=ss["BodyText"], fontSize=7, leading=8.5),
        "cell_head": ParagraphStyle("cell_head", parent=ss["BodyText"], fontSize=7, leading=8.5, alignment=TA_CENTER),
        "pre": ParagraphStyle("pre", parent=ss["Code"], fontSize=6, leading=7),
    }

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.drawCentredString(letter[0] / 2, 0.5 * inch, f"Page {doc.page}")

    story = []
    for b in blocks:
        if b.kind in ("title", "h1", "caption"):
            story.append(Paragraph(escape(b.text), styles[b.kind]))
        elif b.kind == "p":
            story.append(Paragraph(escape(b.text).replace("\n", "<br/>"), styles["p"]))
        elif b.kind == "table" and b.rows:
            ncols = max(len(r) for r in b.rows)
            data = []
            for i, r in enumerate(b.rows):
                style = styles["cell_head"] if i == 0 else styles["cell"]
                data.append([
                    Paragraph(escape(c).replace("\n", "<br/>"), style) for c in r + [""] * (ncols - len(r))
                ])
            first = 6.5 * inch * 0.3
            rest = (6.5 * inch - first) / (ncols - 1) if ncols > 1 else 0
            tbl = Table(data, colWidths=[first] + [rest] * (ncols - 1) if ncols > 1 else None, repeatRows=1)
            tbl.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF4")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story += [tbl, Spacer(1, 8)]
        elif b.kind == "pre":
            story += [Preformatted(b.text, styles["pre"]), Spacer(1, 8)]
        elif b.kind == "pagebreak":
            story.append(PageBreak())

    SimpleDocTemplate(path, pagesize=letter, leftMargin=inch, rightMargin=inch, topMargin=inch, bottomMargin=inch).build(
        story, onFirstPage=footer, onLaterPages=footer
    )
