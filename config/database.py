"""Turn a PostgreSQL connection string into Django database settings.

Kept here so no extra library is needed to read DATABASE_URL.
"""
from urllib.parse import parse_qsl, unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured


def database_from_url(url):
    """Return a Django DATABASES entry for a postgres:// or postgresql:// address.

    Options after the "?" (for example sslmode=require) are passed to the driver.
    The connection is encrypted unless the address says otherwise.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("postgres", "postgresql"):
        raise ImproperlyConfigured("DATABASE_URL shall start with postgres:// or postgresql://.")
    name = unquote(parts.path.lstrip("/"))
    if not parts.hostname or not name:
        raise ImproperlyConfigured("DATABASE_URL shall include a host and a database name.")
    options = dict(parse_qsl(parts.query))
    options.setdefault("sslmode", "require")
    config = _config(parts, name, options)
    # Neon's pooled address (host contains "-pooler") shares connections between
    # requests, so Django shall not keep a server-side cursor open across them.
    if "-pooler" in parts.hostname:
        config["DISABLE_SERVER_SIDE_CURSORS"] = True
    return config


def _config(parts, name, options):
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": name,
        "USER": unquote(parts.username or ""),
        "PASSWORD": unquote(parts.password or ""),
        "HOST": parts.hostname,
        "PORT": str(parts.port or ""),
        "OPTIONS": options,
    }
