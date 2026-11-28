# BRFD SOG Module: Status

Last updated: 2026-11-26 (Hub sign-in and server PDF added after Scott Pourciau approved Authlib and reportlab). Labels: **Confirmed**, **Recommendation**, **Assumption**, **Requires BRFD verification**.

## Live now

Nothing is deployed. The module runs on Scott Pourciau's Mac only (`./run-dev.sh`), with fictional test people. See `MORNING-GUIDE.md` for how to start it and upload SOGs.

## Built (Phases 1 to 5, local)

| Area | State |
|---|---|
| Hub connection layer | Built with the Python standard library: roster pull (`pull_roster`), per-person access check (fail closed), roles. **Not tested against the real Hub** (the app is not registered yet). Tested with mocked answers. |
| Hub sign-in (OpenID Connect) | **Built with Authlib, tested with a mocked Hub only.** Authorization code flow with PKCE S256, matching the Hub's settings (read from the Hub code). Needs `HUB_URL`, `HUB_CLIENT_ID`, `HUB_CLIENT_SECRET` (set by registering the app in the Hub admin). After the Hub answers: roster check, then the Hub per-person check (fail closed), then sign-in. **Never run against the real Hub yet.** Without those settings the local development page is the only way in, and it is closed when DEBUG is off. |
| People and roles | Read-only roster copy keyed by employee ID. Administrator by role row (`make_admin`). Command tier computed from rank plus the Hub flag, grants nothing in v1. |
| Documents | Sections 1 to 6, SOG numbers (Section.Number), "Formerly" numbers, versions that lock when published, one published version per SOG, retire (number never reused), parts split at each Heading 2. |
| Editor | Rich text editor (reused from the prototype). Text cleaned on save by an in-house cleaner (`sop/text.py`, standard library). |
| Import | Word (.docx), HTML, plain text. Many files at once. Old number read from the file name. PDF and .doc give a clear message. |
| Reader | Home, search, sections, SOG page with jump list, earlier versions, text size buttons. Matches the Figma designs (Hub style, gradient tiles). |
| Search | Title and text, new and old numbers, synonyms, retired hidden unless asked. Plain substring matching, same on SQLite and PostgreSQL. |
| Print and PDF | Print layout in the browser (Print button). Server-made PDF (PDF button, `/sop/<number>/pdf/`, also for earlier versions) with letterhead, number box, information strip, revision history, approval line, page numbers. Built-in Helvetica font, so text outside Western European characters may not print. Logo is not in the server PDF (SVG files). Checked by eye on one sample. |
| Sign-off | Assignments at publish (everyone or filtered by rank, station, shift, division), due dates, one sign-off per person per version, locked after signing, Hub check at sign-off (fail closed), starting package (open each SOG, then one confirmation), "Needs your sign-off" lists. |
| Reports | Signed, not yet, overdue by station, shift, division or rank; who is missing; spreadsheet (CSV) export. |
| Admin pages | SOG list, new, edit and publish, import, retire, packages, section names, search words, activity log. |
| Tests | 156 passing (`DJANGO_DEBUG=true python manage.py test`). Fictional data only. |

## Waiting on Scott Pourciau

1. ~~Approve libraries~~ Approved 2026-11-26: Authlib (with its needs `requests` and `cryptography`) and `reportlab` (brings `pillow`). All are in `requirements.txt`.
2. **Register the app in the Hub admin** (a Hub session, his OK for each action; steps in the Hub's `REGISTER-EVAL-MODULE.md`, part 1). Return address: `<module address>/signin/callback/` (local: `http://localhost:8000/signin/callback/`). Leave "Visible to all" unchecked and give access by group or person. Store the client ID, client secret and API token in 1Password. Then run `./run-dev.sh` with them loaded to test one real sign-in.
3. **Hosting go-ahead:** Render and its own Neon project. City-Parish IT to confirm.
4. Nothing is committed to Git yet. Commit, a GitHub repository, and any deploy are his call.

## Open gates (from `BUILD-PLAN-v1.md`)

G5 starting SOG section numbers and count; G6 Section 3 levels; G7 numbering restart approval (Fire Chief or designee); G8 sign-off confirmation standing (Fire Chief or designee and City-Parish legal); G9 source of starting text (partly answered: Word files by upload); G10 launch date and pilot group; G11 WordPress SOG pages; G12 real section names for Sections 1 to 6 (enter them under Manage, Section names).

## Known limits and notes

- Search uses substring matching, not full-text ranking. Good for hundreds of SOGs. [Recommendation to revisit at larger volume]
- "Read" for the starting package means the SOG page was opened. [Assumption]
- The activity log is a plain record of actions, not the tamper-resistant chain from the prototype.
- Published versions and sign-offs are protected in application code, not by database triggers. Use a database role without delete rights on the server. [Recommendation]
- Command rank spellings (Deputy Fire Chief and so on) Require BRFD verification against the Hub rank list. The setting is `SOP_COMMAND_RANKS`.
- The Word importer reads text, headings, lists, tables and links. Pictures are skipped. Complex layouts need a look in the editor before publishing.
