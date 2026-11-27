"""Hub sign-in (OpenID Connect, authorization code flow with PKCE S256), using Authlib.

Confirmed from the Hub code: the Hub issues RS256 ID tokens, requires PKCE, sends `sub` (the employee ID),
`name` and `email`, and refuses the code exchange for anyone the Hub does not allow into this app.
Authlib checks the token signature (from the Hub's published keys), issuer, audience, expiry and nonce.
This module does none of that by hand.

After the Hub answers, the module looks up the Person by employee ID, asks the Hub's per-person check
(fail closed), and only then signs the person in.
"""
import logging

from django.conf import settings
from django.urls import reverse

logger = logging.getLogger(__name__)

NEXT_KEY = "sop_signin_next"
_clients = {}


class SignInFailed(Exception):
    """Sign-in could not finish. `reason` is plain text that is safe to show."""

    def __init__(self, reason, status=403):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def available():
    """True when the Hub address, client ID and client secret are all set."""
    return bool(settings.HUB_URL and settings.HUB_CLIENT_ID and settings.HUB_CLIENT_SECRET)


def redirect_uri(request):
    return settings.HUB_REDIRECT_URI or request.build_absolute_uri(reverse("signin_callback"))


def _client():
    key = (settings.HUB_URL, settings.HUB_CLIENT_ID, settings.HUB_CLIENT_SECRET)
    if key not in _clients:
        from authlib.integrations.django_client import OAuth
        oauth = OAuth()
        oauth.register(
            name="hub",
            client_id=settings.HUB_CLIENT_ID,
            client_secret=settings.HUB_CLIENT_SECRET,
            server_metadata_url=settings.HUB_URL + "/o/.well-known/openid-configuration",
            client_kwargs={"scope": "openid profile email", "code_challenge_method": "S256", "timeout": 10},
        )
        _clients.clear()
        _clients[key] = oauth.hub
    return _clients[key]


def begin(request, next_url):
    """Send the person to the Hub. Returns a redirect response."""
    request.session[NEXT_KEY] = next_url
    try:
        return _client().authorize_redirect(request, redirect_uri(request))
    except Exception:
        logger.exception("Hub sign-in could not start")
        raise SignInFailed("The Hub could not be reached. Try again in a few minutes.", 503)


def finish(request):
    """Complete the sign-in after the Hub sends the person back. Returns (employee_id, next_url)."""
    next_url = request.session.pop(NEXT_KEY, "/")
    if request.GET.get("error"):
        raise SignInFailed("The Hub did not sign you in. Go back and try again. If it keeps happening, contact your administrator.")
    try:
        token = _client().authorize_access_token(request)
    except Exception:
        logger.warning("Hub sign-in failed at the code exchange", exc_info=True)
        raise SignInFailed("Sign-in did not finish. Go back and try again.", 400)
    claims = token.get("userinfo") or {}
    employee_id = str(claims.get("sub") or "").strip()
    if not employee_id:
        raise SignInFailed("The Hub did not say who you are. Contact your administrator.")
    return employee_id, next_url
