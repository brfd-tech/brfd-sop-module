import csv
import datetime

from django.contrib import messages
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from hubconnect.auth import administrator_required, is_administrator, reader_required
from hubconnect.models import Person
from hubconnect.roster import last_good_sync

from . import compare as redline
from . import fileimport, pdf
from . import search as finder
from . import services
from .models import (ActivityLog, Package, Section, SignOff, SignOffAssignment, Sop, Synonym, Version)
from .services import RuleError

PER_PAGE_LOG = 200


# ---------- helpers ----------

def _date(value, label):
    value = (value or "").strip()
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError as error:
        raise RuleError(f"{label} is not a date the module understands (use year-month-day).") from error


def _lines(value):
    return [p.strip() for p in (value or "").replace(",", "\n").splitlines() if p.strip()]


MAX_IMPORT_FILES = 250
IMPORT_LABELS = [("created", "new drafts"), ("new-version", "new draft versions of published SOGs"),
                 ("draft-updated", "drafts updated"), ("unchanged", "unchanged"), ("skipped", "skipped")]


def _viewable_sop(number):
    sop = get_object_or_404(Sop, number=number)
    if not sop.is_viewable or sop.published_version is None:
        raise Http404("No such SOG.")
    return sop


# ---------- readers ----------

@reader_required
def home(request):
    person = request.person
    open_items = list(services.open_assignments(person)[:3])
    recent = (Version.objects.filter(status=Version.PUBLISHED, sop__status=Sop.PUBLISHED)
              .select_related("sop", "sop__section").order_by("-published_at")[:3])
    packages = []
    for package in Package.objects.filter(active=True):
        progress = services.package_progress(person, package)
        if progress["total"] and not progress["all_signed"]:
            packages.append({"package": package, "progress": progress})
    return render(request, "sop/home.html", {
        "open_items": open_items, "recent": recent, "sections": Section.objects.all(), "packages": packages,
        "today": timezone.localdate(),
    })


@reader_required
def search(request):
    q = request.GET.get("q", "").strip()
    section = request.GET.get("section", "").strip()
    include_retired = request.GET.get("retired") == "1"
    needs_mine = request.GET.get("mine") == "1"
    results = finder.search(q, int(section) if section.isdigit() else None, include_retired)
    open_version_ids = set(services.open_assignments(request.person).values_list("version_id", flat=True))
    for r in results:
        r["needs_signoff"] = r["version"].id in open_version_ids
    if needs_mine:
        results = [r for r in results if r["needs_signoff"]]
    return render(request, "sop/search.html", {
        "q": q, "results": results, "sections": Section.objects.all(),
        "section": int(section) if section.isdigit() else None, "include_retired": include_retired,
        "needs_mine": needs_mine,
    })


@reader_required
def sections(request):
    rows = []
    for s in Section.objects.all():
        rows.append({"section": s, "sops": s.sops.filter(status__in=[Sop.PUBLISHED, Sop.RETIRED])
                     .exclude(versions__isnull=True)})
    return render(request, "sop/sections.html", {"rows": rows})


@reader_required
def section_detail(request, number):
    section = get_object_or_404(Section, number=number)
    sops = section.sops.filter(status=Sop.PUBLISHED)
    return render(request, "sop/section_detail.html", {"section": section, "sops": sops})


def _reader_context(request, sop, version, earlier=False):
    person = request.person
    assignment = SignOffAssignment.objects.filter(version=version, employee_id=person.employee_id,
                                                  closed_at__isnull=True).first()
    signed = SignOff.objects.filter(version=version, employee_id=person.employee_id).first()
    parts = list(version.parts.all())
    return {
        "sop": sop, "version": version, "parts": parts, "earlier": earlier,
        "assignment": assignment, "signed": signed,
        "can_sign": bool(assignment) and not signed and not earlier and sop.status == Sop.PUBLISHED,
        "old_numbers": [o.number for o in sop.old_numbers.all()],
        "earlier_versions": sop.versions.filter(status=Version.SUPERSEDED).order_by("-number"),
        "formerly_hit": request.GET.get("formerly", ""),
        "memos": list(sop.memos.all()),
    }


@reader_required
def sop_detail(request, number):
    sop, via_old = finder.find_by_number(number)
    if sop is None:
        raise Http404("No such SOG.")
    if via_old:
        messages.info(request, f"{via_old} is the old number. This SOG is now {sop.number}.")
        return redirect("sop_detail", number=sop.number)
    sop = _viewable_sop(number)
    version = sop.published_version
    services.record_read(request.person, version)
    return render(request, "sop/detail.html", _reader_context(request, sop, version))


@reader_required
def sop_pdf(request, number, vnum=None):
    """Server-made PDF of the current version, or of a named earlier version."""
    sop = _viewable_sop(number)
    if vnum is None:
        version, earlier = sop.published_version, False
    else:
        version = get_object_or_404(sop.versions.exclude(status=Version.DRAFT), number=vnum)
        earlier = version.status != Version.PUBLISHED
    ctx = _reader_context(request, sop, version, earlier=earlier)
    data = pdf.build_pdf(sop, version, ctx["parts"], ctx["old_numbers"], ctx["earlier_versions"],
                         current_label="Earlier version" if earlier else "Current")
    response = HttpResponse(data, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="BRFD-SOG-{sop.number}-v{version.number}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response


@reader_required
def sop_compare(request, number):
    """What changed between two versions. Readers compare published and earlier versions. An administrator
    may also compare the draft (?to=draft) before publishing it."""
    sop = get_object_or_404(Sop, number=number)
    admin = is_administrator(request)
    if not admin and (not sop.is_viewable or sop.published_version is None):
        raise Http404("No such SOG.")
    shown = sop.versions.all() if admin else sop.versions.exclude(status=Version.DRAFT)
    versions = list(shown.order_by("-number"))
    if len(versions) < 2:
        raise Http404("This SOG has only one version.")

    def pick(value, default):
        if value == "draft" and admin:
            return sop.draft_version or default
        try:
            return next(v for v in versions if v.number == int(value))
        except (TypeError, ValueError, StopIteration):
            return default

    newer = pick(request.GET.get("to"), sop.published_version or versions[0])
    older_default = next((v for v in versions if v.number < newer.number), versions[-1])
    older = pick(request.GET.get("from"), older_default)
    if older.number > newer.number:
        older, newer = newer, older
    result = redline.compare(older.body, newer.body)
    return render(request, "sop/compare.html", {"sop": sop, "older": older, "newer": newer, "versions": versions,
                                                "result": result})


@reader_required
def sop_version(request, number, vnum):
    sop = _viewable_sop(number)
    version = get_object_or_404(sop.versions.exclude(status=Version.DRAFT), number=vnum)
    return render(request, "sop/detail.html", _reader_context(request, sop, version, earlier=version.status != Version.PUBLISHED))


@reader_required
@require_POST
def sign(request, number):
    sop = _viewable_sop(number)
    if request.POST.get("understood") != "yes":
        messages.error(request, "Check the box to say you have read and understand this SOG.")
        return redirect("sop_detail", number=sop.number)
    try:
        signoff = services.sign(request.person, sop.published_version)
    except RuleError as error:
        messages.error(request, str(error))
        return redirect("sop_detail", number=sop.number)
    return redirect("signed", version_id=signoff.version_id)


@reader_required
def signed(request, version_id):
    signoff = get_object_or_404(SignOff.objects.select_related("version__sop"), version_id=version_id,
                                employee_id=request.person.employee_id)
    next_item = services.open_assignments(request.person).first()
    return render(request, "sop/signed.html", {"signoff": signoff, "next_item": next_item,
                                               "left": services.open_assignments(request.person).count()})


@reader_required
def my_signoffs(request):
    tab = "signed" if request.GET.get("tab") == "signed" else "to_sign"
    packages = [{"package": p, "progress": services.package_progress(request.person, p)}
                for p in Package.objects.filter(active=True)]
    packages = [p for p in packages if p["progress"]["total"]]
    return render(request, "sop/my_signoffs.html", {
        "tab": tab, "open_items": services.open_assignments(request.person),
        "signed_items": services.signed_list(request.person), "packages": packages,
        "today": timezone.localdate(),
    })


@reader_required
def package_detail(request, pk):
    package = get_object_or_404(Package, pk=pk, active=True)
    return render(request, "sop/package.html", {"package": package,
                                                "progress": services.package_progress(request.person, package)})


@reader_required
@require_POST
def package_sign(request, pk):
    package = get_object_or_404(Package, pk=pk, active=True)
    if request.POST.get("understood") != "yes":
        messages.error(request, "Check the box to say you have read and understand these SOGs.")
        return redirect("package_detail", pk=pk)
    try:
        services.sign_package(request.person, package)
    except RuleError as error:
        messages.error(request, str(error))
        return redirect("package_detail", pk=pk)
    messages.success(request, f"Signed: {package.name}.")
    return redirect("my_signoffs")


# ---------- administrator ----------

@administrator_required
def admin_sops(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    sops = Sop.objects.select_related("section").annotate(n_versions=Count("versions"))
    if q:
        sops = sops.filter(Q(title__icontains=q) | Q(number__icontains=q) | Q(old_numbers__number__icontains=q)).distinct()
    if status in (Sop.DRAFT, Sop.PUBLISHED, Sop.RETIRED):
        sops = sops.filter(status=status)
    elif status == "review":
        sops = sops.filter(pk__in=services.reviews_due().values("pk")).order_by("review_due")
    rows = []
    for s in sops:
        v = s.published_version
        rows.append({"sop": s, "version": v, "draft": s.draft_version,
                     "needs_signoff": bool(v and v.requires_signoff)})
    return render(request, "sop/admin_list.html", {"rows": rows, "q": q, "status": status,
                                                   "reviews_due": services.reviews_due().count(),
                                                   "today": timezone.localdate(),
                                                   "sync": last_good_sync(), "people_count": Person.objects.count()})


@administrator_required
def admin_new(request):
    sections = [(s, services.next_sequence(s)) for s in Section.objects.all()]
    if request.method == "POST":
        try:
            section = get_object_or_404(Section, number=int(request.POST.get("section", "0") or 0))
            sop = services.create_sop(
                request.person, section, request.POST.get("title", ""),
                effective_date=_date(request.POST.get("effective_date"), "Effective date"),
                old_numbers=_lines(request.POST.get("old_numbers")),
                number=request.POST.get("number", ""))
            messages.success(request, f"Created SOG {sop.number}. Add the text, then publish.")
            return redirect("admin_edit", sop_id=sop.pk)
        except (RuleError, ValueError) as error:
            messages.error(request, str(error))
    return render(request, "sop/admin_new.html", {"sections": sections})


def _audience_options():
    active = Person.objects.filter(status=Person.ACTIVE, may_use_app=True, sign_in_locked=False)
    return {key: sorted({v for v in active.values_list(key, flat=True) if v}) for key in services.AUDIENCE_KEYS}


@administrator_required
def admin_edit(request, sop_id):
    sop = get_object_or_404(Sop.objects.select_related("section"), pk=sop_id)
    draft = sop.draft_version
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "revise":
                services.start_revision(request.person, sop)
                messages.success(request, "New version started. Edit it, then publish.")
                return redirect("admin_edit", sop_id=sop.pk)
            if action == "import_file":
                if draft is None:
                    raise RuleError("There is no draft to put the text into.")
                upload = request.FILES.get("file")
                if upload is None:
                    raise RuleError("Choose a file first.")
                notes = services.import_into_draft(request.person, draft, upload)
                messages.success(request, "Text loaded from the file. Review it, then save or publish."
                                 + (" " + " ".join(notes) if notes else ""))
                return redirect("admin_edit", sop_id=sop.pk)
            if action == "review_details":
                services.set_review_details(request.person, sop, request.POST.get("owner", ""),
                                            _date(request.POST.get("review_due"), "Next review"))
                messages.success(request, "Review details saved.")
                return redirect("admin_edit", sop_id=sop.pk)
            if action == "mark_reviewed":
                services.mark_reviewed(request.person, sop, _date(request.POST.get("reviewed_on"), "Reviewed on"))
                messages.success(request, f"Review recorded. Next review {sop.review_due:%b %d, %Y}.")
                return redirect("admin_edit", sop_id=sop.pk)
            if action == "add_memo":
                services.add_memo(request.person, sop, request.POST.get("memo_number", ""),
                                  request.POST.get("memo_title", ""),
                                  _date(request.POST.get("memo_date"), "Memo date"), request.POST.get("memo_url", ""))
                messages.success(request, "Memo linked.")
                return redirect("admin_edit", sop_id=sop.pk)
            if action == "remove_memo":
                services.remove_memo(request.person, sop, request.POST.get("memo_id"))
                messages.success(request, "Memo link removed.")
                return redirect("admin_edit", sop_id=sop.pk)
            if action in ("save", "publish"):
                if draft is None:
                    raise RuleError("There is no draft to save.")
                services.save_draft(
                    request.person, draft, title=request.POST.get("title", ""), body=request.POST.get("body", ""),
                    effective_date=_date(request.POST.get("effective_date"), "Effective date"),
                    change_note=request.POST.get("change_note", ""),
                    requires_signoff=request.POST.get("requires_signoff") == "on",
                    audience={k: request.POST.getlist(k) for k in services.AUDIENCE_KEYS},
                    due_date=_date(request.POST.get("due_date"), "Due date"))
                services.set_old_numbers(request.person, sop, _lines(request.POST.get("old_numbers")))
                if action == "publish":
                    version = services.publish(request.person, draft)
                    messages.success(request, f"Published SOG {sop.number} version {version.number}.")
                    return redirect("sop_detail", number=sop.number)
                messages.success(request, "Draft saved.")
                return redirect("admin_edit", sop_id=sop.pk)
        except RuleError as error:
            messages.error(request, str(error))
        draft = sop.draft_version
    options = _audience_options()
    return render(request, "sop/admin_edit.html", {
        "sop": sop, "draft": draft, "published": sop.published_version,
        "old_numbers": "\n".join(o.number for o in sop.old_numbers.all()),
        "audience_options": options,
        "audience_keys": [(k, options[k], (draft.audience or {}).get(k, []) if draft else []) for k in services.AUDIENCE_KEYS],
        "history": sop.versions.exclude(status=Version.DRAFT).order_by("-number"),
        "memos": sop.memos.all(),
    })


@administrator_required
def admin_import(request):
    """Upload Word, HTML or text files, or a whole folder. Each new file becomes a draft SOG to review and publish.

    The section is read from each file's number (4.2.10 goes to Section 4) unless one is chosen. Files are
    imported in old-number order. Running it again with the same files does not duplicate anything: a file
    whose old number already exists updates that SOG (see services.import_upload).
    """
    results, errors, summary = [], [], {}
    sections = Section.objects.all()
    if request.method == "POST":
        choice = request.POST.get("section", "auto")
        section = None if choice == "auto" else Section.objects.filter(number=choice).first()
        files = [f for f in request.FILES.getlist("files") if not f.name.rsplit("/", 1)[-1].startswith(".")]
        if choice != "auto" and section is None:
            messages.error(request, "Choose a section.")
        elif not files:
            messages.error(request, "Choose at least one file.")
        elif len(files) > MAX_IMPORT_FILES:
            messages.error(request, f"Upload {MAX_IMPORT_FILES} files or fewer at a time.")
        else:
            # New numbers are handed out in import order, so follow the old numbers (2.1.2 before 2.1.10).
            for f in sorted(files, key=lambda upload: fileimport.import_order_key(upload.name)):
                try:
                    results.append(services.import_upload(request.person, section, f))
                except RuleError as error:
                    errors.append({"filename": f.name.rsplit("/", 1)[-1], "message": str(error)})
            for r in results:
                summary[r["action"]] = summary.get(r["action"], 0) + 1
            if results:
                bits = [f"{summary[k]} {label}" for k, label in IMPORT_LABELS if summary.get(k)]
                messages.success(request, "Import finished: " + ", ".join(bits) + ". Nothing is published. "
                                          "Review each draft, then publish.")
    return render(request, "sop/admin_import.html", {"sections": sections, "results": results, "errors": errors,
                                                      "summary": summary, "max_files": MAX_IMPORT_FILES})


@administrator_required
@require_POST
def admin_retire(request, sop_id):
    sop = get_object_or_404(Sop, pk=sop_id)
    try:
        services.retire(request.person, sop, request.POST.get("reason", ""))
        messages.success(request, f"SOG {sop.number} is retired. Its number is kept and never reused.")
    except RuleError as error:
        messages.error(request, str(error))
    return redirect("admin_sops")


@administrator_required
def admin_report_pick(request):
    versions = (Version.objects.filter(status=Version.PUBLISHED, requires_signoff=True)
                .select_related("sop").order_by("sop__section__number", "sop__sort_key"))
    return render(request, "sop/report_pick.html", {"versions": versions})


@administrator_required
def admin_report(request, version_id):
    version = get_object_or_404(Version.objects.select_related("sop"), pk=version_id)
    group = request.GET.get("group", "station")
    report = services.signoff_report(version, group)
    if request.GET.get("format") == "csv":
        services.log_activity(request.person, "report-exported", version.sop.number, f"v{version.number} csv")
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="signoff-{version.sop.number}-v{version.number}.csv"'
        writer = csv.writer(response)
        writer.writerow(["Employee ID", "Name", "Rank", "Station", "Shift", "Division", "Status", "Due date", "Signed at"])
        signed = {s.employee_id: s for s in SignOff.objects.filter(version=version)}
        people = {p.employee_id: p for p in Person.objects.filter(
            employee_id__in=[a.employee_id for a in version.assignments.all()])}
        for a in version.assignments.all():
            p, s = people.get(a.employee_id), signed.get(a.employee_id)
            if s is None and not (p and p.is_active_member):
                continue
            status = "Signed" if s else ("Overdue" if a.due_date and a.due_date < datetime.date.today() else "Not yet")
            writer.writerow([a.employee_id, p.full_name if p else "", p.rank if p else "", p.station if p else "",
                             p.shift if p else "", p.division if p else "", status, a.due_date or "",
                             s.signed_at.strftime("%Y-%m-%d %H:%M") if s else ""])
        return response
    return render(request, "sop/report.html", {"version": version, "report": report,
                                               "groups": ["station", "shift", "division", "rank"]})


@administrator_required
def admin_sections(request):
    if request.method == "POST":
        services.update_section_names(request.person, {s.number: request.POST.get(f"name_{s.number}", "")
                                                       for s in Section.objects.all()})
        messages.success(request, "Section names saved.")
        return redirect("admin_sections")
    return render(request, "sop/admin_sections.html", {"sections": Section.objects.all()})


@administrator_required
def admin_packages(request):
    if request.method == "POST" and request.POST.get("name", "").strip():
        package = Package.objects.create(name=request.POST["name"].strip()[:120])
        services.log_activity(request.person, "package-created", package.name)
        return redirect("admin_package", pk=package.pk)
    return render(request, "sop/admin_packages.html", {"packages": Package.objects.all()})


@administrator_required
def admin_package(request, pk):
    package = get_object_or_404(Package, pk=pk)
    if request.method == "POST":
        try:
            package.name = request.POST.get("name", package.name).strip()[:120] or package.name
            package.description = request.POST.get("description", "").strip()[:300]
            package.due_date = _date(request.POST.get("due_date"), "Due date")
            package.active = request.POST.get("active") == "on"
            package.save()
            services.set_package_items(request.person, package, [i for i in request.POST.getlist("sops") if i.isdigit()])
            messages.success(request, "Package saved.")
            return redirect("admin_package", pk=pk)
        except RuleError as error:
            messages.error(request, str(error))
    chosen = list(package.items.values_list("sop_id", flat=True))
    candidates = Sop.objects.filter(status=Sop.PUBLISHED).select_related("section")
    return render(request, "sop/admin_package.html", {"package": package, "candidates": candidates, "chosen": chosen})


@administrator_required
def admin_synonyms(request):
    if request.method == "POST":
        services.save_synonyms(request.person, request.POST.get("entries", ""))
        messages.success(request, "Search synonyms saved.")
        return redirect("admin_synonyms")
    entries = "\n".join(f"{s.term} = {s.equivalents}" for s in Synonym.objects.all().order_by("term"))
    return render(request, "sop/admin_synonyms.html", {"entries": entries})


@administrator_required
def admin_activity(request):
    return render(request, "sop/admin_activity.html", {"entries": ActivityLog.objects.all()[:PER_PAGE_LOG]})
