"""The rules of the SOG module in one place. Views call these functions and never bend the rules themselves."""
import datetime
import logging
import re

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from hubconnect.hubclient import check_access
from hubconnect.models import Person

from . import fileimport, text
from .models import (SOG_NUMBER_RE, ActivityLog, OldNumber, Package, PackageItem, PackageSignOff, Part, ReadMark,
                     RelatedMemo, Section,
                     SignOff, SignOffAssignment, Sop, Synonym, Version)

log = logging.getLogger("sop")

OLD_NUMBER_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.\-]{0,39}$")
AUDIENCE_KEYS = ("rank", "station", "shift", "division")


class RuleError(Exception):
    """A rule of the module stopped an action. The message is safe to show to the person."""


class AccessDenied(RuleError):
    """The Hub did not confirm this person right now."""


def log_activity(actor, action, target="", detail=""):
    ActivityLog.objects.create(
        actor_employee_id=getattr(actor, "employee_id", "") or "",
        actor_name=getattr(actor, "full_name", "") or "",
        action=action, target=target[:80], detail=(detail or "")[:2000],
    )


# ---------- numbering ----------

def next_sequence(section):
    """The next unused number in a section. Retired SOGs keep their number, so it is never reused.

    With current numbers kept (4.2.10), the next number is past both the highest sequence and the highest
    second part of any number in the section, so Section 4 holding 4.24.3 offers 4.25."""
    sops = Sop.objects.filter(section=section)
    highest = sops.aggregate(m=Max("sequence"))["m"] or 0
    for number in sops.values_list("number", flat=True):
        parts = number.split(".")
        if len(parts) > 1 and parts[1].isdigit():
            highest = max(highest, int(parts[1]))
    return highest + 1


def clean_number(section, number):
    """Check a SOG number the administrator typed (or one read from a file name).

    Phase 1 keeps the department's current numbers (decision 2026-12-10), so any dotted number is allowed
    if it starts with its section's number and is not already used. Returns "" when no number was given.
    """
    number = (number or "").strip()
    if not number:
        return ""
    if not SOG_NUMBER_RE.match(number):
        raise RuleError(f'"{number}" is not a SOG number. Use numbers and dots, like 4.2.10.')
    if number.split(".")[0] != str(section.number):
        raise RuleError(f"SOG {number} does not start with the section number ({section.number}).")
    if Sop.objects.filter(number=number).exists():
        raise RuleError(f"Number {number} is already used (retired numbers are never reused).")
    old = OldNumber.objects.select_related("sop").filter(number=number).first()
    if old:
        raise RuleError(f'{number} is already the "Formerly" number of {old.sop}.')
    return number


def _clean_old_numbers(numbers, sop=None):
    cleaned = []
    for raw in numbers:
        n = (raw or "").strip()
        if not n or n in cleaned:
            continue
        if not OLD_NUMBER_RE.match(n):
            raise RuleError(f'"{n}" is not a number the module can store as a "Formerly" number.')
        taken = OldNumber.objects.filter(number=n)
        if sop is not None:
            taken = taken.exclude(sop=sop)
        if taken.exists():
            raise RuleError(f'"{n}" is already the "Formerly" number of {taken.first().sop}.')
        cleaned.append(n)
    return cleaned


def set_old_numbers(actor, sop, numbers):
    cleaned = _clean_old_numbers(numbers, sop)
    with transaction.atomic():
        sop.old_numbers.exclude(number__in=cleaned).delete()
        have = set(sop.old_numbers.values_list("number", flat=True))
        for n in cleaned:
            if n not in have:
                OldNumber.objects.create(sop=sop, number=n)
    log_activity(actor, "old-numbers", sop.number, ", ".join(cleaned))


# ---------- review cycle and related memos ----------

def add_months(day, months):
    """Same day of the month, `months` later; the last day of the month when that day does not exist."""
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    for d in (day.day, 30, 29, 28):
        try:
            return day.replace(year=year, month=month, day=d)
        except ValueError:
            continue


def set_review_details(actor, sop, owner, review_due):
    sop.owner = (owner or "").strip()[:120]
    sop.review_due = review_due
    sop.save(update_fields=["owner", "review_due", "updated"])
    log_activity(actor, "review-details", sop.number,
                 f"owner {sop.owner or 'not set'}; review due {review_due or 'not set'}")


def mark_reviewed(actor, sop, reviewed_on=None):
    """Record a review with no change to the text, and set the next review date one cycle later."""
    reviewed_on = reviewed_on or timezone.localdate()
    sop.last_reviewed = reviewed_on
    sop.review_due = add_months(reviewed_on, settings.REVIEW_MONTHS)
    sop.save(update_fields=["last_reviewed", "review_due", "updated"])
    log_activity(actor, "reviewed", sop.number, f"reviewed {reviewed_on}; next review {sop.review_due}")


def reviews_due(within_days=60):
    """SOGs in use whose review is overdue or due within `within_days`, soonest first."""
    limit = timezone.localdate() + datetime.timedelta(days=within_days)
    return (Sop.objects.filter(status=Sop.PUBLISHED, review_due__isnull=False, review_due__lte=limit)
            .select_related("section").order_by("review_due", "section__number", "sort_key"))


MEMO_NUMBER_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.\-/ ]{0,39}$")


def add_memo(actor, sop, memo_number, title="", memo_date=None, url=""):
    memo_number = (memo_number or "").strip()
    if not MEMO_NUMBER_RE.match(memo_number):
        raise RuleError("Enter the memo number, for example 2026-50.")
    url = (url or "").strip()
    if url and not url.lower().startswith(("https://", "http://")):
        raise RuleError("The memo link must start with https://")
    if sop.memos.filter(memo_number=memo_number).exists():
        raise RuleError(f"Memo {memo_number} is already linked to this SOG.")
    memo = RelatedMemo.objects.create(sop=sop, memo_number=memo_number, title=(title or "").strip()[:200],
                                      memo_date=memo_date, url=url[:500],
                                      added_by=getattr(actor, "employee_id", "") or "")
    log_activity(actor, "memo-linked", sop.number, f"memo {memo_number}")
    return memo


def remove_memo(actor, sop, memo_id):
    memo = sop.memos.filter(pk=memo_id).first()
    if memo is None:
        raise RuleError("That memo link is not on this SOG.")
    memo.delete()
    log_activity(actor, "memo-unlinked", sop.number, f"memo {memo.memo_number}")


# ---------- creating and editing ----------

def create_sop(actor, section, title, sequence=None, effective_date=None, old_numbers=(), number=None):
    """Create a SOG with its first draft. `number` keeps a current department number (4.2.10). Without it the
    SOG gets Section.Sequence, the next unused number in the section."""
    title = (title or "").strip()
    if not title:
        raise RuleError("Enter a title.")
    number = clean_number(section, number)
    sequence = sequence or next_sequence(section)
    if Sop.objects.filter(section=section, sequence=sequence).exists():
        raise RuleError(f"Number {section.number}.{sequence} is already used (retired numbers are never reused).")
    if not number and Sop.objects.filter(number=f"{section.number}.{sequence}").exists():
        raise RuleError(f"Number {section.number}.{sequence} is already used. Type the number to use.")
    cleaned = _clean_old_numbers(old_numbers)
    if number in cleaned:
        raise RuleError(f'{number} cannot be both the number and a "Formerly" number.')
    with transaction.atomic():
        sop = Sop.objects.create(section=section, sequence=sequence, title=title, number=number)
        Version.objects.create(sop=sop, number=1, title=title, effective_date=effective_date,
                               created_by=getattr(actor, "employee_id", ""))
        for n in cleaned:
            OldNumber.objects.create(sop=sop, number=n)
    log_activity(actor, "sop-created", sop.number, title)
    return sop


def clean_audience(data):
    """Keep only the four known filters, each a list of non-empty strings."""
    out = {}
    for key in AUDIENCE_KEYS:
        values = [str(v).strip() for v in (data or {}).get(key, []) if str(v).strip()]
        if values:
            out[key] = values
    return out


def save_draft(actor, version, *, title, body, effective_date=None, change_note="", requires_signoff=False,
               audience=None, due_date=None):
    if version.is_locked:
        raise RuleError("This version is published. Start a new version to change it.")
    version.title = (title or "").strip()[:200]
    version.body = text.sanitize(body)
    version.effective_date = effective_date
    version.change_note = (change_note or "").strip()[:300]
    version.requires_signoff = bool(requires_signoff)
    version.audience = clean_audience(audience)
    version.due_date = due_date
    version.save()
    return version


def start_revision(actor, sop):
    """Open a draft of the next version, copying the current text. Returns the draft."""
    current = sop.published_version
    if current is None:
        raise RuleError("Only a published SOG can be revised.")
    if sop.status == Sop.RETIRED:
        raise RuleError("This SOG is retired.")
    draft = sop.draft_version
    if draft:
        return draft
    number = (sop.versions.aggregate(m=Max("number"))["m"] or 0) + 1
    draft = Version.objects.create(sop=sop, number=number, title=current.title, body=current.body,
                                   effective_date=current.effective_date, created_by=actor.employee_id)
    log_activity(actor, "revision-started", sop.number, f"v{number}")
    return draft


# ---------- audience ----------

def audience_people(version):
    people = Person.objects.filter(status=Person.ACTIVE, sign_in_locked=False, may_use_app=True)
    for key, values in (version.audience or {}).items():
        if key in AUDIENCE_KEYS and values:
            people = people.filter(**{f"{key}__in": values})
    return people


# ---------- publishing and retiring ----------

def publish(actor, version):
    with transaction.atomic():
        version = Version.objects.select_related("sop").get(pk=version.pk)
        sop = version.sop
        if version.status != Version.DRAFT:
            raise RuleError("This version is already published.")
        if sop.status == Sop.RETIRED:
            raise RuleError("This SOG is retired.")
        if not version.title.strip():
            raise RuleError("Enter a title before publishing.")
        body = text.sanitize(version.body)
        plain = text.to_text(body)
        if not plain:
            raise RuleError("The SOG has no text yet.")
        if version.number > 1 and not version.change_note.strip():
            raise RuleError('Add a short "what changed" note before publishing.')
        now = timezone.now()
        version.body = body
        version.search_text = f"{version.title}\n{plain}"
        version.save()
        version.parts.all().delete()
        for order, (heading, part_html) in enumerate(text.split_parts(body), start=1):
            Part.objects.create(version=version, order=order, heading=heading, body=part_html,
                                text=text.to_text(f"<h2>{heading}</h2>{part_html}"))
        previous = sop.published_version
        if previous:
            previous.status = Version.SUPERSEDED
            previous.save()
        version.status = Version.PUBLISHED
        version.published_at = now
        version.published_by = actor.employee_id
        version.save()
        sop.title = version.title
        sop.status = Sop.PUBLISHED
        if sop.review_due is None:
            sop.review_due = add_months(version.effective_date or timezone.localdate(), settings.REVIEW_MONTHS)
        sop.save()
        SignOffAssignment.objects.filter(version__sop=sop, closed_at__isnull=True).exclude(version=version) \
            .update(closed_at=now)
        assigned = 0
        if version.requires_signoff:
            for person in audience_people(version):
                SignOffAssignment.objects.create(version=version, employee_id=person.employee_id,
                                                 due_date=version.due_date)
                assigned += 1
    log_activity(actor, "published", sop.number, f"v{version.number}; sign-off required for {assigned}" if assigned
                 else f"v{version.number}")
    return version


def retire(actor, sop, reason=""):
    if sop.status != Sop.PUBLISHED:
        raise RuleError("Only a published SOG can be retired.")
    with transaction.atomic():
        sop.status = Sop.RETIRED
        sop.save()
        SignOffAssignment.objects.filter(version__sop=sop, closed_at__isnull=True).update(closed_at=timezone.now())
    log_activity(actor, "retired", sop.number, reason)


# ---------- reading and sign-off ----------

def record_read(person, version):
    if version.status == Version.PUBLISHED:
        ReadMark.objects.get_or_create(employee_id=person.employee_id, version=version)


def _require_hub_ok(person):
    answer = check_access(person.employee_id)
    if not answer["allowed"]:
        raise AccessDenied("Your sign-off could not be confirmed with the Hub right now. Try again in a moment.")


def _create_signoff(person, version, package_signoff=None):
    try:
        with transaction.atomic():
            return SignOff.objects.create(version=version, employee_id=person.employee_id, name=person.full_name,
                                          package=package_signoff)
    except IntegrityError as error:
        raise RuleError("You already signed this version.") from error


def sign(person, version):
    version = Version.objects.select_related("sop").get(pk=version.pk)
    if version.status != Version.PUBLISHED or version.sop.status != Sop.PUBLISHED:
        raise RuleError("This is not the current version of the SOG.")
    if not SignOffAssignment.objects.filter(version=version, employee_id=person.employee_id,
                                            closed_at__isnull=True).exists():
        raise RuleError("This SOG is not on your sign-off list.")
    if SignOff.objects.filter(version=version, employee_id=person.employee_id).exists():
        raise RuleError("You already signed this version.")
    _require_hub_ok(person)
    record_read(person, version)
    signoff = _create_signoff(person, version)
    log_activity(person, "signed", version.sop.number, f"v{version.number}")
    return signoff


def package_versions(package):
    """Current published version of each SOG in the package."""
    versions = []
    for item in package.items.select_related("sop"):
        v = item.sop.published_version
        if v is not None and item.sop.status == Sop.PUBLISHED:
            versions.append(v)
    return versions


def package_progress(person, package):
    versions = package_versions(package)
    read_ids = set(ReadMark.objects.filter(employee_id=person.employee_id, version__in=versions)
                   .values_list("version_id", flat=True))
    signed_ids = set(SignOff.objects.filter(employee_id=person.employee_id, version__in=versions)
                     .values_list("version_id", flat=True))
    return {
        "total": len(versions),
        "read": sum(1 for v in versions if v.id in read_ids or v.id in signed_ids),
        "signed": sum(1 for v in versions if v.id in signed_ids),
        "all_read": bool(versions) and all(v.id in read_ids or v.id in signed_ids for v in versions),
        "all_signed": bool(versions) and all(v.id in signed_ids for v in versions),
        "versions": versions, "read_ids": read_ids | signed_ids, "signed_ids": signed_ids,
    }


def sign_package(person, package):
    progress = package_progress(person, package)
    if not progress["total"]:
        raise RuleError("This package has no published SOGs.")
    if progress["all_signed"]:
        raise RuleError("You already signed this package.")
    if not progress["all_read"]:
        unread = [v.sop.number for v in progress["versions"] if v.id not in progress["read_ids"]]
        raise RuleError("Open each SOG first. Not yet opened: " + ", ".join(unread) + ".")
    _require_hub_ok(person)
    with transaction.atomic():
        ps = PackageSignOff.objects.create(package=package, employee_id=person.employee_id,
                                           versions=[v.id for v in progress["versions"]])
        for v in progress["versions"]:
            if v.id not in progress["signed_ids"]:
                _create_signoff(person, v, ps)
    log_activity(person, "package-signed", package.name, f"{progress['total']} SOGs")
    return ps


def open_assignments(person):
    signed = SignOff.objects.filter(employee_id=person.employee_id).values_list("version_id", flat=True)
    return (SignOffAssignment.objects
            .filter(employee_id=person.employee_id, closed_at__isnull=True, version__status=Version.PUBLISHED,
                    version__sop__status=Sop.PUBLISHED)
            .exclude(version_id__in=signed)
            .select_related("version__sop").order_by("due_date", "version__sop__section__number",
                                                     "version__sop__sort_key"))


def signed_list(person):
    return SignOff.objects.filter(employee_id=person.employee_id).select_related("version__sop").order_by("-signed_at")


# ---------- reports ----------

GROUP_FIELDS = {"station": "station", "shift": "shift", "division": "division", "rank": "rank"}


def signoff_report(version, group_by="station", today=None):
    """Who has and has not signed a version. People who are no longer active members are left out
    unless they signed. Everything comes from the local roster copy."""
    today = today or datetime.date.today()
    group_by = group_by if group_by in GROUP_FIELDS else "station"
    assignments = list(version.assignments.all())
    signed_ids = set(SignOff.objects.filter(version=version).values_list("employee_id", flat=True))
    people = {p.employee_id: p for p in Person.objects.filter(employee_id__in=[a.employee_id for a in assignments])}
    rows, missing = {}, []
    totals = {"total": 0, "signed": 0, "not_yet": 0, "overdue": 0}
    for a in assignments:
        person = people.get(a.employee_id)
        did_sign = a.employee_id in signed_ids
        if not did_sign and not (person and person.is_active_member):
            continue
        group = (getattr(person, GROUP_FIELDS[group_by], "") if person else "") or "Not set"
        row = rows.setdefault(group, {"group": group, "signed": 0, "not_yet": 0, "overdue": 0, "total": 0})
        row["total"] += 1
        totals["total"] += 1
        if did_sign:
            row["signed"] += 1
            totals["signed"] += 1
        else:
            overdue = bool(a.due_date and a.due_date < today)
            row["not_yet"] += 1
            totals["not_yet"] += 1
            if overdue:
                row["overdue"] += 1
                totals["overdue"] += 1
            missing.append({"person": person, "employee_id": a.employee_id, "due_date": a.due_date,
                            "overdue": overdue})
    ordered = sorted(rows.values(), key=lambda r: r["group"])
    missing.sort(key=lambda m: (m["person"].last_name if m["person"] else "", m["employee_id"]))
    return {"group_by": group_by, "rows": ordered, "missing": missing, **totals}


# ---------- small admin helpers ----------

def update_section_names(actor, names):
    """names: {section_number: name}"""
    for number, name in names.items():
        Section.objects.filter(number=number).update(name=(name or "").strip()[:120])
    log_activity(actor, "section-names", "", "Section names updated.")


def set_package_items(actor, package, sop_ids):
    wanted = [int(i) for i in sop_ids]
    with transaction.atomic():
        package.items.exclude(sop_id__in=wanted).delete()
        have = set(package.items.values_list("sop_id", flat=True))
        for order, sop_id in enumerate(wanted):
            if sop_id in have:
                package.items.filter(sop_id=sop_id).update(order=order)
            else:
                PackageItem.objects.create(package=package, sop_id=sop_id, order=order)
    log_activity(actor, "package-updated", package.name, f"{len(wanted)} SOGs")


def save_synonyms(actor, raw_text):
    """One line per entry: 'RIC = rapid intervention crew, rapid intervention'."""
    entries = {}
    for line in (raw_text or "").splitlines():
        if "=" not in line:
            continue
        term, _, rest = line.partition("=")
        term, rest = term.strip().lower(), rest.strip()
        if term and rest:
            entries[term[:60]] = rest[:300]
    with transaction.atomic():
        Synonym.objects.exclude(term__in=entries).delete()
        for term, rest in entries.items():
            Synonym.objects.update_or_create(term=term, defaults={"equivalents": rest})
    log_activity(actor, "synonyms", "", f"{len(entries)} entries")


# ---------- importing files ----------

def read_upload(uploaded):
    """Read an uploaded file safely (size limited) and return (filename, bytes)."""
    data = uploaded.read(fileimport.MAX_UPLOAD_BYTES + 1)
    return uploaded.name, data


def convert_upload(uploaded):
    """Convert an uploaded file to SOG HTML. Raises RuleError with a helpful message."""
    name, data = read_upload(uploaded)
    try:
        return name, fileimport.convert(name, data)
    except fileimport.FileImportError as error:
        raise RuleError(str(error)) from error


def _same_words(a_html, b_html):
    """True when two bodies have the same words, ignoring formatting, spacing and punctuation.

    A refresh from another source (for example the website) formats the same text differently. Only a change
    in the words should count as a change.
    """
    def squash(html):
        return re.sub(r"[^a-z0-9]+", "", text.to_text(html or "").lower())
    return squash(a_html) == squash(b_html)


def import_upload(actor, section, uploaded):
    """Import one uploaded file. Nothing is published. Safe to run again with the same files.

    A leading number in the file name ("4.2.10 Rapid Intervention Crew.docx") is the "Formerly" number.
    - If no SOG has that old number: create a new draft SOG. `section` may be None, and then the
      section is the first part of the old number (4.2.10 goes to Section 4).
    - If a SOG already has that old number, nothing is duplicated:
        draft exists and text differs  -> the draft's text is replaced ("draft-updated")
        published and text differs     -> a new draft version is opened with the new text ("new-version")
        the words are the same         -> nothing changes ("unchanged"); formatting differences are ignored
        retired                        -> nothing changes ("skipped")
    Returns a result dict with an `action` and the SOG.
    """
    name, converted = convert_upload(uploaded)
    old_number, name_title = fileimport.split_filename(name)
    title = (converted.title or name_title).strip()[:200]
    new_body = text.sanitize(converted.html)
    result = {"filename": name, "notes": converted.notes, "old_number": old_number}

    existing = None
    if old_number:
        existing = Sop.objects.filter(number=old_number).first()
        if existing is None:
            old = OldNumber.objects.select_related("sop").filter(number=old_number).first()
            existing = old.sop if old else None
    if existing:
        sop = existing
        result["sop"] = sop
        if sop.status == Sop.RETIRED:
            return {**result, "action": "skipped", "notes": result["notes"] + ["This SOG is retired. Nothing changed."]}
        draft, published = sop.draft_version, sop.published_version
        if draft:
            if _same_words(draft.body, new_body):
                return {**result, "action": "unchanged"}
            save_draft(actor, draft, title=draft.title, body=new_body, effective_date=draft.effective_date,
                       change_note=draft.change_note, requires_signoff=draft.requires_signoff,
                       audience=draft.audience, due_date=draft.due_date)
            log_activity(actor, "file-imported", sop.number, f"{name} into draft v{draft.number}")
            return {**result, "action": "draft-updated"}
        if published:
            if _same_words(published.body, new_body):
                return {**result, "action": "unchanged"}
            draft = start_revision(actor, sop)
            save_draft(actor, draft, title=published.title, body=new_body, effective_date=published.effective_date,
                       change_note="Updated from an imported file.")
            log_activity(actor, "file-imported", sop.number, f"{name} as draft v{draft.number}")
            return {**result, "action": "new-version"}

    if section is None:
        first = old_number.split(".")[0] if old_number else ""
        section = Section.objects.filter(number=first).first() if first.isdigit() else None
        if section is None:
            raise RuleError("Could not tell the section: the file name has no number that starts with a section "
                            "number. Choose a section and import this file by itself.")
    # Phase 1 keeps current numbers: the number in the file name becomes the SOG number (not "Formerly").
    sop = create_sop(actor, section, title, number=old_number or None)
    draft = sop.draft_version
    save_draft(actor, draft, title=title, body=converted.html)
    log_activity(actor, "file-imported", sop.number, f"{name}")
    return {**result, "sop": sop, "action": "created"}


def import_into_draft(actor, version, uploaded):
    """Replace a draft's text with the text of an uploaded file. Returns the notes list."""
    if version.is_locked:
        raise RuleError("This version is published. Start a new version first.")
    name, converted = convert_upload(uploaded)
    version.body = text.sanitize(converted.html)
    if not version.title.strip() and converted.title:
        version.title = converted.title[:200]
    version.save()
    log_activity(actor, "file-imported", version.sop.number, f"{name} into draft v{version.number}")
    return converted.notes
