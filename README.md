# BRFD SOG Module

Separate Django module for Baton Rouge Fire Department SOGs. Signs people in through the BRFD Project Hub and reads the roster from the Hub. See `CLAUDE.md` for working rules and `STATUS.md` for the current state.

Plans live in the older prototype folder: `~/BRFD SOP Management App/V1-SPEC.md` (what v1 does) and `BUILD-PLAN-v1.md` (phases and decisions).

## Quick start (local, fictional test people)

```bash
./run-dev.sh
```

See `MORNING-GUIDE.md` for uploading SOGs, sign-off, packages, reports, and print or Save as PDF.

## Setup

Needs Python 3.12 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # then set values (see the file). Never commit .env.
python manage.py migrate
DJANGO_DEBUG=true python manage.py runserver 8000
```

- App: http://localhost:8000/ (local test sign-in, DEBUG only)
- Health check: http://localhost:8000/healthz

The Hub runs on port 8001 locally, so this module uses 8000.

## Run the tests

```bash
DJANGO_DEBUG=true python manage.py test
```

Tests use fictional data only.

## Folders

| Folder | What it is |
|---|---|
| `config/` | Settings, URLs, database helper (pattern copied from the Hub) |
| `hubconnect/` | Hub client (roster pull, access check), people and roles, sign-in layer. Hub OpenID Connect sign-in (Authlib). |
| `sop/` | Sections, SOGs, versions, parts, file import, search, sign-offs, reports, activity log |
| `static/sop/` | Stylesheet with Hub tokens, scripts (editor, text size), Montserrat and Roboto fonts, official logo files |
| `templates/` | Page templates |

## Settings

All settings come from environment variables or a local `.env`. Names are listed in `.env.example`. There are no secrets in the code or in Git.
