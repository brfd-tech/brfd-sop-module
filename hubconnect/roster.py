"""Copy the Hub roster into the local read-only people table."""
from django.db import transaction
from django.utils import timezone

from .hubclient import HubUnavailable, fetch_roster
from .models import Person, RosterSync

FIELDS = ("first_name", "last_name", "work_email", "rank", "station", "unit", "shift", "division", "status")


def _clean(value):
    return "" if value is None else str(value).strip()


def apply_roster(members):
    """Write a list of Hub member dicts into Person rows. Returns (added, updated, removed).

    People missing from the feed are marked not allowed (may_use_app False), never deleted, so past
    sign-offs keep their name. Rows with no employee ID are skipped.
    """
    added = updated = 0
    seen = set()
    with transaction.atomic():
        existing = {p.employee_id: p for p in Person.objects.all()}
        for m in members:
            eid = _clean(m.get("employee_id"))
            if not eid:
                continue
            seen.add(eid)
            values = {f: _clean(m.get(f)) for f in FIELDS}
            values["status"] = values["status"].lower() or "active"
            values["sign_in_locked"] = bool(m.get("sign_in_locked"))
            values["may_use_app"] = bool(m.get("may_use_app"))
            values["may_hold_elevated_role"] = bool(m.get("may_hold_elevated_role"))
            person = existing.get(eid)
            if person is None:
                Person.objects.create(employee_id=eid, **values)
                added += 1
                continue
            if any(getattr(person, k) != v for k, v in values.items()):
                for k, v in values.items():
                    setattr(person, k, v)
                person.save()
                updated += 1
        removed = Person.objects.exclude(employee_id__in=seen).filter(may_use_app=True).update(may_use_app=False)
    return added, updated, removed


def pull_roster():
    """Pull the roster from the Hub and apply it. Returns the RosterSync row."""
    sync = RosterSync.objects.create()
    try:
        members = fetch_roster()
        sync.added, sync.updated, sync.removed = apply_roster(members)
        sync.ok = True
        sync.note = f"{len(members)} members in the feed."
    except HubUnavailable as error:
        sync.note = str(error)[:300]
    sync.finished = timezone.now()
    sync.save()
    return sync


def last_good_sync():
    return RosterSync.objects.filter(ok=True).order_by("-started").first()
