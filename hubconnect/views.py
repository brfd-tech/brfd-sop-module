from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from sop.services import log_activity

from . import oidc
from .auth import administrator_required, sign_in, sign_out
from .hubclient import check_access
from .models import Person
from .roster import last_good_sync, pull_roster


def _safe_next(request):
    target = request.POST.get("next") or request.GET.get("next") or "/"
    ok = url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return target if ok else "/"


def signin(request):
    """Sign-in page. Hub sign-in comes when approved. Local development uses a people picker."""
    if request.person:
        return redirect(_safe_next(request))
    if oidc.available():
        try:
            return oidc.begin(request, _safe_next(request))
        except oidc.SignInFailed as exc:
            return render(request, "hubconnect/signin_error.html", {"reason": exc.reason}, status=exc.status)
    if not settings.DEBUG:
        return render(request, "hubconnect/hub_not_ready.html", status=503)
    # Local development only: pick a person from the local roster copy. Never reachable when DEBUG is off.
    if request.method == "POST":
        person = Person.objects.filter(employee_id=request.POST.get("employee_id", "")).first()
        if person and check_access(person.employee_id)["allowed"]:
            sign_in(request, person)
            log_activity(person, "sign-in", "", "Local development sign-in.")
            return redirect(_safe_next(request))
        messages.error(request, "That person is not allowed in.")
    people = [p for p in Person.objects.all() if p.is_active_member]
    return render(request, "hubconnect/dev_signin.html", {"people": people, "next": _safe_next(request)})


def signin_callback(request):
    """The Hub sends the person back here. Sign in only if the Hub and the local roster both allow it."""
    if not oidc.available():
        return render(request, "hubconnect/hub_not_ready.html", status=503)
    try:
        employee_id, next_url = oidc.finish(request)
        person = Person.objects.filter(employee_id=employee_id).first()
        if person is None or not person.is_active_member:
            raise oidc.SignInFailed("Your name is not on the SOG module roster yet. Contact your administrator.")
        if not check_access(employee_id)["allowed"]:
            raise oidc.SignInFailed("The Hub does not allow you into this app right now.")
    except oidc.SignInFailed as exc:
        return render(request, "hubconnect/signin_error.html", {"reason": exc.reason}, status=exc.status)
    sign_in(request, person)
    log_activity(person, "sign-in", "", "Signed in through the Hub.")
    ok = url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return redirect(next_url if ok else "/")


@require_POST
def signout(request):
    sign_out(request)
    return redirect("signin")


@administrator_required
@require_POST
def roster_refresh(request):
    sync = pull_roster()
    if sync.ok:
        messages.success(request, f"Roster updated: {sync.added} added, {sync.updated} changed, {sync.removed} removed.")
    else:
        messages.error(request, f"Roster not updated. {sync.note}")
    log_activity(request.person, "roster-refresh", "", f"ok={sync.ok}; {sync.note}")
    return redirect(request.POST.get("next") or "admin_sops")
