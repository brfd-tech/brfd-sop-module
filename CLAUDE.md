# BRFD SOG Module: Claude Code instructions

The BRFD SOG Module lets every Active Baton Rouge Fire Department member find and read a current SOG, print it or save a PDF, and sign off that they have read and understand it. It is a separate Django module. It signs people in through the BRFD Project Hub and reads the roster from the Hub. This folder (`~/Projects/brfd-sop-module`) is the only working copy.

## Where things stand

- Phases 0 to 5 are built and deployed to a test site on Render (`brfd-sop-test`, merging to `main` deploys it). Hub sign-in (Authlib) has been verified against the real Hub, server-made PDF (reportlab) is built, and 162 SOGs are imported as drafts (nothing published). Read STATUS.md first for the current state and open items, and MORNING-GUIDE.md for how Scott runs it.
- Plan and design files live in `~/BRFD SOP Management App` (the older prototype folder, kept as reference): `V1-SPEC.md`, `BUILD-PLAN-v1.md`, `DECISIONS.md`. The screen designs are in the Figma file "BRFD SOP Module v1 Screens".
- The older prototype in `~/BRFD SOP Management App/app` is reference only. Do not edit it and do not copy its login, roster, groups, audit chain, routing or importer code.

## Hub rules (never do Hub work from this folder)

- The Hub is `~/Projects/brfd-hub` (repository `rspourciau-cloud/brfd-hub`). Hub changes, Hub admin actions, access groups and app records are made only in a Hub session with Scott Pourciau's explicit OK for each action.
- The Hub is the source of truth for people. This module keeps a read-only roster copy keyed by employee ID (MUNIS number). It never edits the roster.
- Sign-in uses the Hub's OpenID Connect (PKCE, authorization code flow). The module calls the Hub's per-person check at sign-in and at each sign-off, and denies if the Hub cannot be reached (fail closed).
- Do not call the Hub on every page view. The Hub limits API requests (120 a minute is an open question in the Hub's STATUS.md).

## Stack

- Django 5.1 line (Python 3.12 or newer), PostgreSQL on this module's own Neon project, gunicorn, WhiteNoise. Same pattern as the Hub.
- Two apps: `hubconnect` (Hub sign-in, roster copy, roles) and `sop` (sections, SOGs, versions, parts, search, PDF, sign-offs, reports, activity log).
- Approved libraries only (see `requirements.txt`). Any new library needs Scott Pourciau's approval first. Approved 2026-11-26: Authlib (plus `requests`, `cryptography`) and `reportlab` (plus `pillow`). HTML cleaning, Word import and the Hub client use only the Python standard library on purpose.
- Django's admin site is off on purpose.
- Local run: `./run-dev.sh` (sets DEBUG, migrates, adds fictional test people, serves on port 8000; the Hub uses 8001). Test sign-in works only with DEBUG on.
- Commands: `seed_demo [--with-sops]` (fictional data, DEBUG only), `make_admin <employee_id>`, `pull_roster` (needs HUB_URL and HUB_API_TOKEN in the environment).

## Cautions

- Use fictional data in code, tests, docs and examples. Never copy real names or employee IDs into this repository.
- Never print, paste or commit secrets: Django secret key, `DATABASE_URL`, Hub client ID and secret, Hub API token. Project credentials belong in 1Password. `.env` is ignored by Git; only `.env.example` (names only) is committed. Scott types hosting secrets into Render himself.
- Do not change Render, Neon or GitHub settings, or create remote repositories, without Scott's explicit OK for that action.
- Published SOG versions are immutable. A change makes a new version. Retired numbers are never reused.
- The app never rewrites SOG wording. SOG content accuracy is the department's job.
- Official logo files in `static/sop/brand/` are copies of the BRFD Final Logo Package. Do not edit or recolor them.

## How changes are made

1. Branch from `main`. Never commit directly to `main`.
2. Code changes: `DJANGO_DEBUG=true python manage.py test` must pass (virtual environment active). Add tests with fictional data.
3. Update README.md for how-to changes and STATUS.md for what changed.
4. Open a pull request. Merge, and delete branches, only when Scott says so.
5. Merging to `main` is intended to deploy to Render once the service exists. Inspect every migration before merging.

## Writing standards

Plain, professional language for fire service readers. Scott is not a full-time developer, so explain steps simply. No em dashes. Use "shall" for requirements and "may" for permissions in policy text. Use a space in unit names (E 1, L 3, CH 35). Mark each item Confirmed, Recommendation, Assumption or Requires BRFD verification. Do not invent BRFD policy.
