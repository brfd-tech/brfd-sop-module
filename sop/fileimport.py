"""Turn an uploaded Word, HTML or text file into SOG text (HTML) using only the Python standard library.

A Word file (.docx) is a zip of XML files. This reads the text, headings, bold, italic, underline, links,
bullet and numbered lists, and tables. Images, text boxes, headers, footers and footnotes are not imported.
Everything is cleaned by text.sanitize() before it is stored. Files are never opened by any other program.
PDF and old .doc files cannot be read; the message says what to do instead.
"""
import html as htmllib
import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from . import text

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_XML_BYTES = 30 * 1024 * 1024

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


class FileImportError(Exception):
    """The file cannot be imported. The message is safe to show."""


@dataclass
class Converted:
    html: str
    title: str = ""
    notes: list = field(default_factory=list)


FILENAME_NUMBER = re.compile(r"^\s*(\d{1,3}(?:\.\d{1,3})+)[\s_\-:]+(.*)$")


def split_filename(filename):
    """'4.2.10 Rapid Intervention Crew.docx' -> ('4.2.10', 'Rapid Intervention Crew'). No number -> (None, title)."""
    base = posixpath.basename((filename or "").replace("\\", "/"))
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", base)
    stem = re.sub(r"[_]+", " ", stem).strip()
    m = FILENAME_NUMBER.match(stem)
    if m and m.group(2).strip():
        return m.group(1), m.group(2).strip()
    return None, stem or "Untitled SOG"


def import_order_key(filename):
    """Sort key for a batch: old number in numeric order (2.1.2 before 2.1.10), then files with no number by name.

    New numbers are handed out in the order files are imported, so the batch is sorted before importing.
    """
    old, title = split_filename(filename)
    if old:
        return (0, tuple(int(part) for part in old.split(".")), title.lower())
    return (1, (), (title or filename or "").lower())


# ---------- Word (.docx) ----------

def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _read_xml(zf, name, required=False):
    try:
        info = zf.getinfo(name)
    except KeyError:
        if required:
            raise FileImportError("This does not look like a Word (.docx) file.")
        return None
    if info.file_size > MAX_XML_BYTES:
        raise FileImportError("This Word file is too large to import.")
    try:
        return ET.fromstring(zf.read(name))
    except ET.ParseError as error:
        raise FileImportError("The Word file could not be read.") from error


def _attr(el, name):
    return None if el is None else el.get(W + name)


def _styles(zf):
    root = _read_xml(zf, "word/styles.xml")
    names = {}
    if root is not None:
        for st in root.iter(W + "style"):
            sid = st.get(W + "styleId")
            name = st.find(W + "name")
            if sid and name is not None:
                names[sid] = (name.get(W + "val") or "").lower()
    return names


def _numbering(zf):
    """Return {(numId): {ilvl: numFmt}} so bullets and numbered lists can be told apart."""
    root = _read_xml(zf, "word/numbering.xml")
    result = {}
    if root is None:
        return result
    abstract = {}
    for a in root.iter(W + "abstractNum"):
        levels = {}
        for lvl in a.iter(W + "lvl"):
            fmt = lvl.find(W + "numFmt")
            levels[lvl.get(W + "ilvl") or "0"] = (fmt.get(W + "val") if fmt is not None else "decimal")
        abstract[a.get(W + "abstractNumId")] = levels
    for n in root.iter(W + "num"):
        ref = n.find(W + "abstractNumId")
        if ref is not None:
            result[n.get(W + "numId")] = abstract.get(ref.get(W + "val"), {})
    return result


def _relationships(zf):
    root = _read_xml(zf, "word/_rels/document.xml.rels")
    links = {}
    if root is not None:
        for rel in root:
            if rel.get("TargetMode") == "External" and rel.get("Id") and rel.get("Target"):
                links[rel.get("Id")] = rel.get("Target")
    return links


class _Docx:
    def __init__(self, zf):
        self.styles = _styles(zf)
        self.numbering = _numbering(zf)
        self.links = _relationships(zf)
        self.images = 0
        self.title = ""

    # inline content of a paragraph or table cell
    def inline(self, el):
        out = []
        for child in el:
            tag = _local(child.tag)
            if tag == "r":
                out.append(self.run(child))
            elif tag == "hyperlink":
                inner = self.inline(child)
                href = self.links.get(child.get(R + "id"), "")
                out.append(f'<a href="{htmllib.escape(href, quote=True)}">{inner}</a>' if href and inner.strip() else inner)
            elif tag in ("ins", "smartTag", "sdt", "sdtContent", "fldSimple", "customXml"):
                out.append(self.inline(child))
        return "".join(out)

    def run(self, r):
        props = r.find(W + "rPr")
        bold = italic = underline = False
        if props is not None:
            b, i, u = props.find(W + "b"), props.find(W + "i"), props.find(W + "u")
            bold = b is not None and _attr(b, "val") not in ("0", "false")
            italic = i is not None and _attr(i, "val") not in ("0", "false")
            underline = u is not None and _attr(u, "val") not in ("none", "0", "false")
        pieces = []
        for node in r:
            tag = _local(node.tag)
            if tag == "t":
                pieces.append(htmllib.escape(node.text or "", quote=False))
            elif tag == "tab":
                pieces.append(" ")
            elif tag == "br" and _attr(node, "type") not in ("page", "column"):
                pieces.append("<br>")
            elif tag in ("drawing", "pict", "object"):
                self.images += 1
        content = "".join(pieces)
        if not content.strip() and "<br>" not in content:
            return content
        if bold:
            content = f"<strong>{content}</strong>"
        if italic:
            content = f"<em>{content}</em>"
        if underline:
            content = f"<u>{content}</u>"
        return content

    def paragraph_info(self, p):
        props = p.find(W + "pPr")
        style = ""
        level = None
        num = None
        if props is not None:
            ps = props.find(W + "pStyle")
            style = self.styles.get(_attr(ps, "val") or "", (_attr(ps, "val") or "").lower())
            numpr = props.find(W + "numPr")
            if numpr is not None:
                num_id = _attr(numpr.find(W + "numId"), "val")
                ilvl = _attr(numpr.find(W + "ilvl"), "val") or "0"
                if num_id and num_id != "0":
                    num = (num_id, ilvl)
        m = re.match(r"^(?:heading|header)\s*(\d)$", style)
        if m:
            level = int(m.group(1))
        return style, level, num

    def is_bullet(self, num):
        num_id, ilvl = num
        fmt = self.numbering.get(num_id, {}).get(ilvl)
        return fmt == "bullet" if fmt is not None else True

    def table(self, tbl):
        look = tbl.find(f"{W}tblPr/{W}tblLook")
        first_row_header = False
        if look is not None:
            fr = _attr(look, "firstRow")
            val = _attr(look, "val")
            first_row_header = fr == "1" or (val is not None and len(val) >= 4 and int(val, 16) & 0x0020 != 0
                                             if re.fullmatch(r"[0-9A-Fa-f]+", val or "") else False)
        rows = []
        for ri, tr in enumerate(tbl.findall(W + "tr")):
            cells = []
            for tc in tr.findall(W + "tc"):
                paras = [self.inline(p) for p in tc.iter(W + "p")]
                content = "<br>".join(p for p in paras if p.strip())
                tag = "th" if (ri == 0 and first_row_header) else "td"
                span = tc.find(f"{W}tcPr/{W}gridSpan")
                attr = f' colspan="{_attr(span, "val")}"' if span is not None and (_attr(span, "val") or "").isdigit() else ""
                cells.append(f"<{tag}{attr}>{content or '&nbsp;'}</{tag}>")
            if cells:
                rows.append("<tr>" + "".join(cells) + "</tr>")
        return "<table><tbody>" + "".join(rows) + "</tbody></table>" if rows else ""


def _render_list(items):
    out, stack = [], []
    for level, ordered, content in items:
        tag = "ol" if ordered else "ul"
        while len(stack) > level + 1:
            out.append(f"</li></{stack.pop()}>")
        if len(stack) == level + 1:
            if stack[-1] != tag:
                out.append(f"</li></{stack.pop()}><{tag}>")
                stack.append(tag)
            else:
                out.append("</li>")
        else:
            while len(stack) < level + 1:
                out.append(f"<{tag}>")
                stack.append(tag)
        out.append(f"<li>{content}")
    while stack:
        out.append(f"</li></{stack.pop()}>")
    return "".join(out)


def docx_to_html(data):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise FileImportError("This does not look like a Word (.docx) file.") from error
    with zf:
        root = _read_xml(zf, "word/document.xml", required=True)
        doc = _Docx(zf)
    body = root.find(W + "body")
    if body is None:
        raise FileImportError("The Word file has no text.")
    out, pending = [], []

    def flush():
        if pending:
            out.append(_render_list(pending))
            pending.clear()

    for el in body:
        tag = _local(el.tag)
        if tag == "p":
            style, level, num = doc.paragraph_info(el)
            content = doc.inline(el).strip()
            plain = text.to_text(content)
            if not plain:
                flush()
                continue
            if style == "title" and not doc.title and not out:
                doc.title = plain
                flush()
                continue
            if num is not None and level is None:
                pending.append((int(num[1]) if num[1].isdigit() else 0, not doc.is_bullet(num), content))
                continue
            flush()
            if level is not None:
                h = {1: "h2", 2: "h3"}.get(level, "h4")
                out.append(f"<{h}>{htmllib.escape(plain, quote=False)}</{h}>")
            else:
                out.append(f"<p>{content}</p>")
        elif tag == "tbl":
            flush()
            out.append(doc.table(el))
    flush()
    notes = []
    if doc.images:
        notes.append(f"{doc.images} picture or drawing was not imported." if doc.images == 1
                     else f"{doc.images} pictures or drawings were not imported.")
    html_out = "".join(out)
    if not text.to_text(html_out):
        raise FileImportError("The Word file has no text the module can read.")
    return Converted(html=html_out, title=doc.title, notes=notes)


# ---------- other formats ----------

def _decode(data):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def plain_to_html(raw):
    blocks = re.split(r"\n\s*\n", raw.replace("\r\n", "\n").replace("\r", "\n").strip())
    out = []
    for b in blocks:
        b = b.strip("\n")
        if b.strip():
            out.append("<p>" + "<br>".join(htmllib.escape(line.strip(), quote=False) for line in b.split("\n")) + "</p>")
    return "".join(out)


def convert(filename, data):
    """Return Converted for an uploaded file's bytes. Raises FileImportError with a helpful message."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise FileImportError("This file is larger than 15 MB.")
    if not data:
        raise FileImportError("This file is empty.")
    ext = posixpath.splitext((filename or "").lower())[1]
    if ext == ".docx":
        return docx_to_html(data)
    if ext in (".html", ".htm"):
        raw = _decode(data)
        m = re.search(r"<title[^>]*>(.*?)</title>", raw, flags=re.I | re.S)
        title = text.to_text(m.group(1)).replace("\n", " ") if m else ""
        cleaned = text.sanitize(raw)
        if not text.to_text(cleaned):
            raise FileImportError("The HTML file has no text.")
        return Converted(html=cleaned, title=title)
    if ext in (".txt", ".md", ".text"):
        converted = plain_to_html(_decode(data))
        if not converted:
            raise FileImportError("The text file is empty.")
        return Converted(html=converted)
    if ext == ".pdf":
        raise FileImportError("PDF files cannot be read yet. Open the PDF in Word and save it as a Word (.docx) file, "
                              "or copy the text and paste it into the editor.")
    if ext == ".doc":
        raise FileImportError("Old Word (.doc) files cannot be read. Open it in Word and use Save As, then choose "
                              "Word Document (.docx).")
    raise FileImportError("This file type is not supported. Use Word (.docx), HTML, or plain text.")
