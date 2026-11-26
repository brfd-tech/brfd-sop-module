"""Server-made PDF of one SOP version, using reportlab.

Reads the same cleaned HTML the reader page shows (see sop/text.py for the allowed tags) and lays it out on
Letter paper with the BRFD letterhead, an information strip, revision history and an approval line.
Fonts are the PDF built-in Helvetica family, so characters outside Western European text may not print.
The official logo files are SVG and are not placed in the server PDF; the letterhead is text. [Recommendation:
add svglib later if the logo is wanted on the PDF.]
"""
import io
from html import escape
from html.parser import HTMLParser

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

NAVY = colors.HexColor("#0c2340")
RED = colors.HexColor("#c8102e")
MUTED = colors.HexColor("#5b6572")
LINE = colors.HexColor("#c9d0d8")

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=10.5, leading=15, alignment=TA_LEFT, spaceAfter=6)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=NAVY,
                    spaceBefore=12, spaceAfter=6)
H3 = ParagraphStyle("h3", parent=H2, fontSize=12, leading=16, spaceBefore=8)
H4 = ParagraphStyle("h4", parent=H2, fontSize=10.5, leading=14, spaceBefore=6)
QUOTE = ParagraphStyle("quote", parent=BODY, leftIndent=18, textColor=MUTED)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=9.5, leading=13, spaceAfter=0)
CELL_HEAD = ParagraphStyle("cellhead", parent=CELL, fontName="Helvetica-Bold")
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, leading=10, textColor=MUTED, spaceAfter=0)

INLINE = {"strong": "b", "em": "i", "u": "u", "sup": "super", "sub": "sub"}
HEADINGS = {"h2": H2, "h3": H3, "h4": H4}


class _Builder(HTMLParser):
    """Turns cleaned HTML into reportlab flowables."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.flow = []
        self.buf = []
        self.style = BODY
        self.lists = []      # stack of {"kind", "items"}
        self.table = None    # {"rows": [], "row": None, "cell": None}

    # ----- helpers
    def _text(self):
        return "".join(self.buf).strip()

    def _flush(self):
        text = self._text()
        self.buf = []
        if not text:
            return
        if self.table is not None and self.table["cell"] is not None:
            self.table["cell"].append(text)
        elif self.lists and self.lists[-1]["open_li"]:
            self.lists[-1]["items"].append(Paragraph(text, BODY))
        else:
            self.flow.append(Paragraph(text, self.style))

    # ----- parser callbacks
    def handle_starttag(self, tag, attrs):
        if tag in INLINE:
            self.buf.append(f"<{INLINE[tag]}>")
        elif tag == "a":
            href = dict(attrs).get("href") or ""
            self.buf.append(f'<a href="{escape(href, quote=True)}" color="#0b5cad">' if href else "<a>")
        elif tag == "br":
            self.buf.append("<br/>")
        elif tag in HEADINGS:
            self._flush()
            self.style = HEADINGS[tag]
        elif tag == "blockquote":
            self._flush()
            self.style = QUOTE
        elif tag == "p":
            self._flush()
        elif tag in ("ul", "ol"):
            self._flush()
            self.lists.append({"kind": tag, "items": [], "open_li": False})
        elif tag == "li" and self.lists:
            self._flush()
            self.lists[-1]["open_li"] = True
            self.lists[-1]["items"].append(None)  # marks the start of an item
        elif tag == "table":
            self._flush()
            self.table = {"rows": [], "row": None, "cell": None, "head": False}
        elif tag == "tr" and self.table is not None:
            self.table["row"] = []
        elif tag in ("td", "th") and self.table is not None:
            self.table["cell"] = []
            self.table["head"] = self.table["head"] or tag == "th"

    def handle_endtag(self, tag):
        if tag in INLINE:
            self.buf.append(f"</{INLINE[tag]}>")
        elif tag == "a":
            self.buf.append("</a>")
        elif tag in HEADINGS or tag in ("blockquote", "p"):
            self._flush()
            self.style = BODY
        elif tag == "li" and self.lists:
            self._flush()
            self.lists[-1]["open_li"] = False
        elif tag in ("ul", "ol") and self.lists:
            self._flush()
            self._close_list()
        elif tag in ("td", "th") and self.table is not None and self.table["cell"] is not None:
            self._flush()
            is_head = tag == "th"
            text = "<br/>".join(self.table["cell"]) or " "
            self.table["row"].append(Paragraph(text, CELL_HEAD if is_head else CELL))
            self.table["cell"] = None
        elif tag == "tr" and self.table is not None and self.table["row"] is not None:
            if self.table["row"]:
                self.table["rows"].append(self.table["row"])
            self.table["row"] = None
        elif tag == "table" and self.table is not None:
            self._close_table()

    def handle_data(self, data):
        self.buf.append(escape(data))

    # ----- closers
    def _close_list(self):
        group = self.lists.pop()
        items, current = [], None
        for entry in group["items"]:
            if entry is None:
                current = []
                items.append(current)
            elif current is not None:
                current.append(entry)
        flowables = [ListItem(part or [Paragraph("", BODY)]) for part in items]
        if not flowables:
            return
        kind = {"bulletType": "1", "bulletFormat": "%s."} if group["kind"] == "ol" else {"bulletType": "bullet", "start": "•"}
        built = ListFlowable(flowables, leftIndent=18, bulletFontName="Helvetica", bulletFontSize=10, **kind)
        if self.lists and self.lists[-1]["open_li"]:
            self.lists[-1]["items"].append(built)
        else:
            self.flow.append(built)

    def _close_table(self):
        rows = self.table["rows"]
        self.table = None
        if not rows:
            return
        width = max(len(r) for r in rows)
        rows = [r + [Paragraph(" ", CELL)] * (width - len(r)) for r in rows]
        table = Table(rows, colWidths=[(letter[0] - 2 * inch) / width] * width, repeatRows=1)
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, LINE),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef1f5")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ]))
        self.flow.extend([table, Spacer(1, 8)])

    def finish(self):
        self._flush()
        while self.lists:
            self._close_list()
        return self.flow


def body_flowables(html):
    builder = _Builder()
    builder.feed(html or "")
    builder.close()
    return builder.finish()


def _footer(sop, version):
    label = f"Baton Rouge Fire Department  |  SOP {sop.number}  |  Version {version.number}  |  Printed {timezone.localdate():%b %d, %Y}"

    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(inch, 0.55 * inch, label)
        canvas.drawRightString(letter[0] - inch, 0.55 * inch, f"Page {doc.page}")
        canvas.restoreState()
    return draw


def build_pdf(sop, version, parts, old_numbers, earlier_versions, *, current_label="Current"):
    """Return the PDF bytes for one version. `parts` are Part rows in order."""
    buffer = io.BytesIO()
    title = f"SOP {sop.number}: {version.title}"
    doc = SimpleDocTemplate(buffer, pagesize=letter, leftMargin=inch, rightMargin=inch, topMargin=0.9 * inch,
                            bottomMargin=0.9 * inch, title=title, author="Baton Rouge Fire Department",
                            subject="Standard Operating Guideline")
    story = [
        Paragraph("BATON ROUGE FIRE DEPARTMENT", ParagraphStyle("lh", parent=BODY, fontName="Helvetica-Bold",
                                                                fontSize=11, textColor=NAVY, spaceAfter=0)),
        Paragraph("STANDARD OPERATING GUIDELINES", ParagraphStyle("lh2", parent=SMALL, spaceAfter=4)),
    ]
    rule = Table([[""]], colWidths=[letter[0] - 2 * inch], rowHeights=[3])
    rule.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), RED)]))
    story += [rule, Spacer(1, 12)]

    number_box = Table([[Paragraph(f"<font size=8 color='#c9d0d8'>SOP</font><br/><b>{escape(sop.number)}</b>",
                                   ParagraphStyle("nb", parent=BODY, fontSize=18, leading=20, textColor=colors.white,
                                                  spaceAfter=0)),
                         Paragraph(escape(version.title), ParagraphStyle("tt", parent=H2, fontSize=20, leading=24,
                                                                         spaceBefore=0, spaceAfter=0))]],
                       colWidths=[1.1 * inch, letter[0] - 3.1 * inch])
    number_box.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                    ("LEFTPADDING", (0, 0), (0, 0), 10), ("LEFTPADDING", (1, 0), (1, 0), 14)]))
    story += [number_box, Spacer(1, 10)]

    info = [("Effective", f"{version.effective_date:%b %d, %Y}" if version.effective_date else "Not set"),
            ("Version", str(version.number)), ("Section", str(sop.section.number))]
    if old_numbers:
        info.append(("Formerly", ", ".join(old_numbers)))
    info.append(("Status", "Retired" if sop.status == "retired" else current_label))
    strip = Table([[Paragraph(f"<font size=7 color='#5b6572'>{k.upper()}</font><br/>{escape(v)}", CELL) for k, v in info]])
    strip.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
                               ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f6f8fa"))]))
    story += [strip, Spacer(1, 10)]

    wrote = False
    for part in parts:
        if part.heading:
            story.append(Paragraph(escape(part.heading), H2))
        story.extend(body_flowables(part.body))
        wrote = wrote or bool(part.heading or part.body)
    if not wrote:
        story.append(Paragraph("This version has no text.", BODY))

    history = [[Paragraph("Version", CELL_HEAD), Paragraph("Date", CELL_HEAD), Paragraph("Change", CELL_HEAD)]]
    rows = [version] + list(earlier_versions)
    for v in rows:
        date = f"{v.published_at:%b %d, %Y}" if v.published_at else ""
        history.append([Paragraph(str(v.number), CELL), Paragraph(date, CELL),
                        Paragraph(escape(v.change_note or "First version"), CELL)])
    table = Table(history, colWidths=[0.8 * inch, 1.2 * inch, letter[0] - 4 * inch], repeatRows=1)
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, LINE), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef1f5")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    sign = Table([["", ""], [Paragraph("Approved by (Fire Chief or designee)", SMALL), Paragraph("Date", SMALL)]],
                 colWidths=[4 * inch, 2 * inch - 0.0], rowHeights=[28, 12])
    sign.setStyle(TableStyle([("LINEBELOW", (0, 0), (0, 0), 0.75, NAVY), ("LINEBELOW", (1, 0), (1, 0), 0.75, NAVY)]))
    story.append(KeepTogether([Spacer(1, 14), Paragraph("REVISION HISTORY", SMALL), Spacer(1, 4), table,
                               Spacer(1, 18), sign]))

    footer = _footer(sop, version)
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
