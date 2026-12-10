# BRFD SOG Module: Status

Last updated: 2026-12-10 (repository moved to brfd-tech; Phase 1 changes: current numbers kept, compare versions, review dates, related memos). Labels: **Confirmed**, **Recommendation**, **Assumption**, **Requires BRFD verification**.

## Live now

- **Confirmed:** a test site runs on Render at `https://brfd-sop-test.onrender.com` (service `brfd-sop-test`), with its own Neon project `brfd-sop-module`. Merging to `main` deploys it. The health check (`/healthz`) answers "ok".
- **Confirmed:** Hub sign-in works against the real Hub. The Hub app record is "SOG Module" (slug `sop-module`), "Visible to all" is unchecked, and only Scott Pourciau has access. He is the only administrator.
- **Confirmed:** the roster was pulled from the Hub (551 people). Refresh it from Render Shell with `python manage.py pull_roster`. A daily refresh is defined in `render.yaml` as the cron job `brfd-sop-roster-refresh` (10:00 UTC). It runs only after Scott Pourciau creates it in Render and types its three secrets.
- **Confirmed:** 162 SOGs are in as **drafts**: 161 imported from the Cowork files in `~/Desktop/SOG Import`, plus placeholder SOG 4.59 "Mechanical CPR - LUCAS Device" (Formerly 4.12.5), which holds the number until the real policy text is supplied. **Nothing is published.** Sections 1 to 6 do not have real names yet.
- **Requires BRFD verification:** SOG content. The five SOGs with phone numbers (Formerly 3.1.19, 3.1.22, 3.1.23, 3.1.26, 5.1.7) were held back by the website pull tool for a person to check.

## Phase 1 decisions (2026-12-10)

- **Confirmed (Scott Pourciau):** this module becomes the Hub SOP module. Phase 1 moves the current SOGs in as they are; fixing the SOGs themselves is a later, separate effort.
- **Confirmed (Scott Pourciau):** keep the department's current SOG numbers (4.2.10 stays 4.2.10). The numbering restart (gate G7) is set aside until the cleanup.
- **Confirmed (Scott Pourciau):** Clint Sanchez's First Who SOG library is the official text for the move.
- **Confirmed:** the working repository is now `brfd-tech/brfd-sop-module`. The Render test site still deploys from the old `rspourciau-cloud/brfd-sop-module` copy until Scott Pourciau switches it.
- Recommendation doc: https://claude.ai/artifact/8eu5HUmA4TY6nR7rsYuNGz

## Phase 1 additions (on branch, not yet merged)

| Area | State |
|---|---|
| Current numbers | SOG numbers can be any dotted number that starts with the section (4.2.10, 3.1.22). They sort in natural order. New SOG form takes a number. Import uses the number in the file name as the SOG number. Migration 0003 puts the 162 drafts made under the restart back on their current numbers where safe and logs each change; any it cannot move safely keep their number for a person to check. |
| Compare versions | "See what changed" on every SOG with more than one version: removed words in red strikethrough, new words highlighted. The administrator can compare a draft with the published version before publishing. Words only. |
| Review cycle | Each SOG has an owner, a next review date and a last reviewed date. First publish sets the next review one cycle after the effective date (`SOP_REVIEW_MONTHS`, default 12). "Record review" moves it forward. Manage list filter "Due for review" (overdue or due within 60 days). The cycle length Requires BRFD verification. |
| Related memos | Each SOG can list the memos that changed or explain it (number, subject, date, link). Readers see them on the SOG page. |

## Built (Phases 1 to 5)

| Area | State |
|---|---|
| Hub connection layer | Built with the Python standard library: roster pull (`pull_roster`), per-person access check (fail closed), roles. Roster pull verified against the real Hub. Per-person check verified through sign-in. Also tested with mocked answers. |
| Hub sign-in (OpenID Connect) | **Built with Authlib. Verified by Scott Pourciau on the test site.** Authorization code flow with PKCE S256, matching the Hub's settings (read from the Hub code). Needs `HUB_URL`, `HUB_CLIENT_ID`, `HUB_CLIENT_SECRET` (set in Render by Scott Pourciau). Without those settings the local development page is the only way in, and it is closed when DEBUG is off. |
| People and roles | Read-only roster copy keyed by employee ID. Administrator by role row (`make_admin`). Command tier computed from rank plus the Hub flag, grants nothing in v1. |
| Documents | Sections 1 to 6, SOG numbers (current department numbers since 2026-12-10), "Formerly" numbers, versions that lock when published, one published version per SOG, retire (number never reused), parts split at each Heading 2. |
| Editor | Rich text editor (reused from the prototype). Text cleaned on save by an in-house cleaner (`sop/text.py`, standard library). |
| Import | Word (.docx), HTML, plain text. A whole folder at once, safe to repeat: files are matched to existing SOGs by the number in the file name (current number first, then "Formerly" numbers), and sections are detected from it. Unchanged files are skipped, and change detection compares words only (formatting is ignored). A changed draft is updated, and a changed published SOG gets a new version. PDF and .doc give a clear message. |
| Website pull | `tools/website_pull/`: a read-only script run in a browser tab where Scott Pourciau is signed in to the department site, plus `build_import_folder.py`, which makes an import folder. It only reads the site. It matched the first Cowork import word for word for 159 of 161 SOGs. SOGs that exist only as memos are not on the section pages. See its README. |
| Reader | Home, search, sections, SOG page with jump list, earlier versions, text size buttons. Matches the Figma designs (Hub style, gradient tiles). |
| Search | Title and text, new and old numbers, synonyms, retired hidden unless asked. Plain substring matching, same on SQLite and PostgreSQL. |
| Print and PDF | Print layout in the browser (Print button). Server-made PDF (PDF button, `/sop/<number>/pdf/`, also for earlier versions) with letterhead, number box, information strip, revision history, approval line, page numbers. Built-in Helvetica font, so text outside Western European characters may not print. Logo is not in the server PDF (SVG files). Checked by eye on one sample. |
| Sign-off | Assignments at publish (everyone or filtered by rank, station, shift, division), due dates, one sign-off per person per version, locked after signing, Hub check at sign-off (fail closed), starting package (open each SOG, then one confirmation), "Needs your sign-off" lists. |
| Reports | Signed, not yet, overdue by station, shift, division or rank; who is missing; spreadsheet (CSV) export. |
| Admin pages | SOG list, new, edit and publish, import, retire, packages, section names, search words, activity log. |
| Tests | 171 passing (`DJANGO_DEBUG=true python manage.py test`). Fictional data only. |

## Waiting on Scott Pourciau

1. **Name Sections 1 to 6** (Manage, Section names).
2. **Review and publish a first group** with effective dates. Test sign-off with a second person.
3. **Supply the real SOG 4.12.5 (LUCAS) policy text**, or decide to leave the placeholder. The 2026-50 memo found on the site is only a cover memo.
4. **Check the five held-back SOGs** that contain phone numbers.
5. **Housekeeping:** confirm the Hub API token was regenerated (it was shown once in a screenshot during setup), raise Neon's 1-day restore window, create the daily roster refresh cron job in Render (steps in the pull request), and delete the five merged remote branches and the two scratch files in Downloads (`sog_pull.json`, the memo PDF).
6. **Hosting go-ahead:** City-Parish IT to confirm Render and Neon for production. [Requires BRFD verification]

## Open gates (from `BUILD-PLAN-v1.md`)

G5 starting SOG section numbers and count; G6 Section 3 levels; G7 numbering restart approval (Fire Chief or designee; set aside for Phase 1, current numbers kept); G8 sign-off confirmation standing (Fire Chief or designee and City-Parish legal); G9 source of starting text (partly answered: Word files by upload); G10 launch date and pilot group; G11 WordPress SOG pages; G12 real section names for Sections 1 to 6 (enter them under Manage, Section names).

## Known limits and notes

- Search uses substring matching, not full-text ranking. Good for hundreds of SOGs. [Recommendation to revisit at larger volume]
- "Read" for the starting package means the SOG page was opened. [Assumption]
- The activity log is a plain record of actions, not the tamper-resistant chain from the prototype.
- Published versions and sign-offs are protected in application code, not by database triggers. Use a database role without delete rights on the server. [Recommendation]
- Command rank spellings (Deputy Fire Chief and so on) Require BRFD verification against the Hub rank list. The setting is `SOP_COMMAND_RANKS`.
- The Word importer reads text, headings, lists, tables and links. Pictures are skipped. Complex layouts need a look in the editor before publishing.
