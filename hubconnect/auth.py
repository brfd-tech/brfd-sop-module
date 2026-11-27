"""Who is signed in, and what they may do.

Sign-in is a swappable layer. Today the only way in is the local development page (DEBUG only).
The Hub sign-in (OpenID Connect) plugs in at hubconnect.oidc once the library is approved and the
app is registered in the Hub. Everything else in the module reads request.person and request.roles.
"""
from functools import wraps

from django.conf import settings
from django.shortcuts import redirect, render
from django.utils.http import urlencode

from .models import Person, Role

SESSION_KEY = "sop_employee_id"


def roles_for(person):
    """Roles for a person: rows in the Role table, plus Command by rank when the Hub allows it."""
    roles = set(Role.objects.filter(employee_id=person.employee_id).values_list("role", flat=True))
    if person.may_hold_elevated_role and person.rank in settings.COMMAND_RANKS:
        roles.add(Role.COMMAND)
    return roles


def sign_in(request, person):
    request.session.cycle_key()
    request.session[SESSION_KEY] = person.employee_id
    request.session.set_expiry(settings.SESSION_COOKIE_AGE)
    request.person = person
    request.roles = frozenset(roles_for(person))


def sign_out(request):
    request.session.flush()
    request.person = None
    request.roles = frozenset()


class PersonMiddleware:
    """Attach request.person and request.roles. A person who is no longer allowed is signed out.

    The check uses the local roster copy, so page views never call the Hub. The Hub is asked at
    sign-in and at each sign-off.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.person = None
        request.roles = frozenset()
        employee_id = request.session.get(SESSION_KEY)
        if employee_id:
            person = Person.objects.filter(employee_id=employee_id).first()
            if person and person.is_active_member:
                request.person = person
                request.roles = frozenset(roles_for(person))
            else:
                request.session.flush()
        return self.get_response(request)


def reader_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.person:
            return redirect(f"{settings.LOGIN_URL}?{urlencode({'next': request.get_full_path()})}")
        return view(request, *args, **kwargs)
    return wrapper


def administrator_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.person:
            return redirect(f"{settings.LOGIN_URL}?{urlencode({'next': request.get_full_path()})}")
        if Role.ADMINISTRATOR not in request.roles:
            return render(request, "hubconnect/forbidden.html", status=403)
        return view(request, *args, **kwargs)
    return wrapper


def is_administrator(request):
    return bool(request.person) and Role.ADMINISTRATOR in request.roles
