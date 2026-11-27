"""Finding SOPs: by new number, by old ("Formerly") number, and by words in the title and text.

Works the same on SQLite (local) and PostgreSQL (server): plain substring matching on the stored
text, with a synonym list. For a few hundred SOPs this is fast and predictable. PostgreSQL full-text
search can replace it later if volume ever needs it.
"""
import re

from django.db.models import Q
from django.utils.html import escape
from django.utils.safestring import mark_safe

from .models import OldNumber, Sop, Synonym, Version

NUMBERISH = re.compile(r"^\d{1,3}(\.\d{1,3})*$")
WORD = re.compile(r"[\w.\-]+")
LIMIT = 50


def alternatives(query):
    """The query plus versions of it with each synonym swapped in (RIC <-> rapid intervention crew)."""
    q = query.lower().strip()
    alts = {q}
    for syn in Synonym.objects.all():
        forms = [syn.term.lower()] + [w.lower() for w in syn.words()]
        for form in forms:
            pattern = r"(?<!\w)" + re.escape(form) + r"(?!\w)"
            if re.search(pattern, q):
                for other in forms:
                    if other != form:
                        alts.add(re.sub(pattern, other, q))
    return alts


def find_by_number(number):
    """Return (sop, matched_old_number) for a new or old number. matched_old_number is None for a new number."""
    number = (number or "").strip()
    sop = Sop.objects.filter(number=number).first()
    if sop:
        return sop, None
    old = OldNumber.objects.select_related("sop").filter(number=number).first()
    return (old.sop, old.number) if old else (None, None)


def _snippet(text, words, width=90):
    body = text.split("\n", 1)[1] if "\n" in text else text
    body = re.sub(r"\s+", " ", body)
    low = body.lower()
    hit = min((low.find(w) for w in words if low.find(w) >= 0), default=-1)
    if hit < 0:
        return body[: width * 2].strip() + ("..." if len(body) > width * 2 else "")
    start = max(0, hit - width // 2)
    piece = body[start:start + width * 2].strip()
    return ("..." if start else "") + piece + ("..." if start + width * 2 < len(body) else "")


def highlight(snippet, words):
    """Escape the snippet, then wrap each search word in <mark>. Safe to render."""
    safe = escape(snippet)
    for w in sorted({w for w in words if len(w) > 1}, key=len, reverse=True):
        safe = re.sub("(" + re.escape(escape(w)) + ")", r"<mark>\1</mark>", safe, flags=re.I)
    return mark_safe(safe)


def search(query, section=None, include_retired=False):
    """Return ranked results: [{sop, version, score, snippet, formerly}]. Empty query returns nothing."""
    q = (query or "").strip()
    if not q:
        return []
    statuses = [Sop.PUBLISHED] + ([Sop.RETIRED] if include_retired else [])
    versions = Version.objects.filter(status=Version.PUBLISHED, sop__status__in=statuses) \
        .select_related("sop", "sop__section").prefetch_related("sop__old_numbers")
    if section:
        versions = versions.filter(sop__section__number=section)
    by_sop = {v.sop_id: v for v in versions}
    found = {}

    def add(sop_id, score, formerly=None, words=()):
        if sop_id not in by_sop:
            return
        if sop_id not in found or score > found[sop_id]["score"]:
            found[sop_id] = {"score": score, "formerly": formerly, "words": list(words)}

    if NUMBERISH.match(q):
        for v in versions:
            n = v.sop.number
            if n == q:
                add(v.sop_id, 100)
            elif n.startswith(q + "."):
                add(v.sop_id, 40)
        for old in OldNumber.objects.filter(Q(number=q) | Q(number__startswith=q + ".")):
            add(old.sop_id, 90 if old.number == q else 35, formerly=old.number)

    for alt in alternatives(q):
        words = WORD.findall(alt)
        if not words:
            continue
        matches = versions
        for w in words:
            matches = matches.filter(Q(title__icontains=w) | Q(search_text__icontains=w))
        for v in matches:
            title_hits = sum(1 for w in words if w in v.title.lower())
            add(v.sop_id, 10 + 10 * title_hits, words=words)

    results = []
    for sop_id, info in found.items():
        v = by_sop[sop_id]
        words = info["words"] or WORD.findall(q.lower())
        results.append({
            "sop": v.sop, "version": v, "score": info["score"], "words": words,
            "snippet": highlight(_snippet(v.search_text, words), words),
            "formerly": info["formerly"],
        })
    results.sort(key=lambda r: (-r["score"], r["sop"].section.number, r["sop"].sequence))
    return results[:LIMIT]
