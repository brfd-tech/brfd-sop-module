"""Values every page needs: who is signed in, what they may do, and how many sign-offs wait for them."""
from hubconnect.auth import is_administrator
from hubconnect.models import Role

from . import services


def nav(request):
    person = getattr(request, "person", None)
    return {
        "person": person,
        "is_admin": is_administrator(request),
        "is_command": person is not None and Role.COMMAND in getattr(request, "roles", ()),
        "open_signoff_count": services.open_assignments(person).count() if person else 0,
    }
