"""Cleaning and reading SOG text (HTML) using only the Python standard library.

sanitize() keeps a small allowlist of tags and drops everything else. It exists because pasted text
from Word or a web page carries styles, scripts and odd tags. A dedicated cleaner library (nh3) may
replace it once approved; the tests in sop/tests_text.py shall keep passing either way.
"""
import html
import re
from html.parser import HTMLParser

ALLOWED = {
    "p", "br", "h2", "h3", "h4", "ul", "ol", "li", "strong", "em", "u", "table", "thead", "tbody", "tr", "th", "td",
    "a", "mark", "sup", "sub", "blockquote",
}
RENAME = {"b": "strong", "i": "em", "div": "p", "h1": "h2", "h5": "h4", "h6": "h4"}
VOID = {"br"}
DROP_WITH_CONTENT = {"script", "style", "iframe", "object", "embed", "svg", "form", "noscript", "template",
                     "head", "title", "textarea", "select", "button", "math"}
SAFE_SCHEMES = ("http:", "https:", "mailto:")
BLOCKS = {"p", "h2", "h3", "h4", "li", "tr", "blockquote", "br", "table", "ul", "ol"}


def _safe_href(value):
    cleaned = re.sub(r"[\x00-\x20\x7f]+", "", value or "")
    if cleaned.startswith("#") or cleaned.lower().startswith(SAFE_SCHEMES):
        return cleaned
    return None


class _Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.stack = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in DROP_WITH_CONTENT:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        tag = RENAME.get(tag, tag)
        if tag not in ALLOWED:
            return
        attrs = dict(attrs)
        extra = ""
        if tag == "a":
            href = _safe_href(attrs.get("href"))
            if href:
                extra = f' href="{html.escape(href, quote=True)}" rel="noopener noreferrer"'
        elif tag in ("td", "th"):
            for name in ("colspan", "rowspan"):
                v = (attrs.get(name) or "").strip()
                if v.isdigit() and 1 <= int(v) <= 50:
                    extra += f' {name}="{int(v)}"'
        self.out.append(f"<{tag}{extra}>")
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        tag = RENAME.get(tag.lower(), tag.lower())
        if tag in ALLOWED and tag not in VOID and not self.skip_depth and self.stack and self.stack[-1] == tag:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in DROP_WITH_CONTENT:
            if self.skip_depth:
                self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        tag = RENAME.get(tag, tag)
        if tag in VOID or tag not in self.stack:
            return
        while self.stack:
            top = self.stack.pop()
            self.out.append(f"</{top}>")
            if top == tag:
                break

    def handle_data(self, data):
        if not self.skip_depth:
            self.out.append(html.escape(data, quote=False))

    def result(self):
        while self.stack:
            self.out.append(f"</{self.stack.pop()}>")
        return "".join(self.out)


def sanitize(markup):
    """Return safe HTML. Comments, scripts, styles, event handlers and unknown tags are removed."""
    cleaner = _Cleaner()
    cleaner.feed(markup or "")
    cleaner.close()
    return cleaner.result()


class _TextGrabber(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def to_text(markup):
    """Plain text of HTML, one line per block, spaces squeezed."""
    grabber = _TextGrabber()
    grabber.feed(markup or "")
    grabber.close()
    lines = [re.sub(r"\s+", " ", line).strip() for line in "".join(grabber.parts).split("\n")]
    return "\n".join(line for line in lines if line)


def split_parts(markup):
    """Split cleaned HTML into [(heading, html)] at each <h2>. Text before the first <h2> is its own part."""
    markup = markup or ""
    pieces = [p for p in re.split(r"(?=<h2[ >])", markup) if p.strip()]
    parts = []
    for piece in pieces:
        m = re.match(r"<h2[^>]*>(.*?)</h2>", piece, flags=re.S)
        if m:
            heading = to_text(m.group(1)).replace("\n", " ")
            body = piece[m.end():]
        else:
            heading, body = "", piece
        parts.append((heading, body))
    return parts
