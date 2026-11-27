"""Talking to the BRFD Project Hub. Uses only the Python standard library.

Rules (BUILD-PLAN-v1.md, Section 3.3):
- The module asks the Hub at sign-in and at each sign-off. It does not call the Hub on page views.
- If the Hub cannot be reached, the answer is "not allowed" (fail closed).
- Local development with no Hub settings may use the local copy of people, and only when DEBUG is on.
"""
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings

log = logging.getLogger("hubconnect")


class HubUnavailable(Exception):
    """The Hub is not configured, cannot be reached, or sent a bad answer."""


def is_configured():
    return bool(settings.HUB_URL and settings.HUB_API_TOKEN)


def _get(path, timeout=10):
    """GET a Hub path with the app token. Returns (status_code, parsed_json)."""
    if not is_configured():
        raise HubUnavailable("The Hub connection is not set up.")
    request = urllib.request.Request(
        settings.HUB_URL + path,
        headers={"Authorization": f"Bearer {settings.HUB_API_TOKEN}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https address from settings)
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read().decode("utf-8"))
        except (ValueError, OSError):
            body = {}
        if error.code in (403, 404):
            return error.code, body
        log.warning("Hub answered %s for %s", error.code, path.split("?")[0])
        raise HubUnavailable(f"The Hub answered {error.code}.") from error
    except (urllib.error.URLError, OSError, ValueError) as error:
        log.warning("Hub request failed for %s: %s", path.split("?")[0], type(error).__name__)
        raise HubUnavailable("The Hub could not be reached.") from error


def fetch_roster():
    """Return the list of member dicts from /api/roster/?all=1 (includes on leave and separated)."""
    status, body = _get("/api/roster/?all=1", timeout=30)
    members = body.get("members")
    if status != 200 or not isinstance(members, list):
        raise HubUnavailable("The Hub sent a roster the module cannot read.")
    return members


def check_access(employee_id):
    """May this person use the module right now? Returns a dict, never raises.

    {"allowed": bool, "reason": str}. Any failure means allowed is False (fail closed).
    """
    if not is_configured():
        if settings.DEBUG:
            from .models import Person
            person = Person.objects.filter(employee_id=employee_id).first()
            allowed = bool(person and person.is_active_member)
            return {"allowed": allowed, "reason": "local" if allowed else "not an active local person"}
        return {"allowed": False, "reason": "hub not configured"}
    try:
        status, body = _get(f"/api/members/{urllib.request.quote(str(employee_id), safe='')}/access/", timeout=8)
    except HubUnavailable:
        return {"allowed": False, "reason": "hub unreachable"}
    if status == 200 and body.get("allowed") is True and not body.get("sign_in_locked"):
        return {"allowed": True, "reason": "hub"}
    return {"allowed": False, "reason": "hub says no"}
