"""Show what changed between two versions of a SOG: deleted words in red strikethrough, new words highlighted.

Works on the plain text of each version, one line per paragraph, list item or heading, so formatting changes are
not shown as changes. Standard library only (difflib). The output is escaped HTML, safe to mark as safe.
"""
import difflib
from html import escape

from . import text


def _lines(markup):
    return [line for line in text.to_text(markup).split("\n") if line.strip()]


def _words(line):
    return line.split(" ")


def _inline(old_line, new_line):
    """One changed paragraph: word-level changes inside it."""
    old_words, new_words = _words(old_line), _words(new_line)
    out = []
    matcher = difflib.SequenceMatcher(a=old_words, b=new_words, autojunk=False)
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        if op == "equal":
            out.append(escape(" ".join(old_words[a1:a2])))
            continue
        if op in ("delete", "replace"):
            out.append(f'<del class="rl-del">{escape(" ".join(old_words[a1:a2]))}</del>')
        if op in ("insert", "replace"):
            out.append(f'<ins class="rl-ins">{escape(" ".join(new_words[b1:b2]))}</ins>')
    return " ".join(out)


def compare(old_markup, new_markup):
    """Return {"rows": [html paragraph, ...], "added": n, "removed": n, "changed": n}.

    Each row is one paragraph of the newer version, with deleted text kept in place (never silently dropped)."""
    old, new = _lines(old_markup), _lines(new_markup)
    rows, counts = [], {"added": 0, "removed": 0, "changed": 0}
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        if op == "equal":
            rows += [{"kind": "same", "html": escape(line)} for line in old[a1:a2]]
        elif op == "delete":
            counts["removed"] += a2 - a1
            rows += [{"kind": "removed", "html": f'<del class="rl-del">{escape(line)}</del>'} for line in old[a1:a2]]
        elif op == "insert":
            counts["added"] += b2 - b1
            rows += [{"kind": "added", "html": f'<ins class="rl-ins">{escape(line)}</ins>'} for line in new[b1:b2]]
        else:  # replace: pair lines up; leftovers are whole removals or additions
            olds, news = old[a1:a2], new[b1:b2]
            for i in range(max(len(olds), len(news))):
                if i < len(olds) and i < len(news):
                    counts["changed"] += 1
                    rows.append({"kind": "changed", "html": _inline(olds[i], news[i])})
                elif i < len(olds):
                    counts["removed"] += 1
                    rows.append({"kind": "removed", "html": f'<del class="rl-del">{escape(olds[i])}</del>'})
                else:
                    counts["added"] += 1
                    rows.append({"kind": "added", "html": f'<ins class="rl-ins">{escape(news[i])}</ins>'})
    return {"rows": rows, **counts}
