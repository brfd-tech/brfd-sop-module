# Pull SOGs from the department website

Refreshes the SOG module from the department extranet (`batonrougefiredepartment.com`, signed-in area).
**Read only**: nothing here writes to the website. No password is typed or stored; the pull runs inside a
browser tab where you are already signed in.

## Why it needs a list of numbers
The website keeps each section as one long page, and its heading levels are not consistent, so a program cannot
tell "a group of SOGs" from "a SOG with numbered sub-parts". The department's own decision, the "Formerly"
numbers of the SOGs already in the module, is used as the list.

## Steps
1. **Pull** (in a browser tab signed in to the extranet): load `pull_sog_pages.js`, run
   `await window.pullSogPages(KNOWN_NUMBERS)`, then `window.downloadSogPull(result)`. The download needs the
   person's OK. It saves `sog_pull.json` (about 1.3 MB). Claude can do this step in Chrome.
2. **Build the files:** `python3 tools/website_pull/build_import_folder.py sog_pull.json "SOG Pull"`.
   SOGs containing phone numbers go to `_needs-review` instead of the import folders. Check each, then run again
   with `--allow NUMBER` for the ones that are fine.
3. **Import:** Manage, Import files, choose the whole `SOG Pull` folder. Leave the section on "Detect from each
   file's number". The summary says what happened to each file:
   new draft, new draft version of a published SOG, draft updated, or unchanged. The module compares words only,
   so formatting differences do not count as changes. Nothing is published until you review it.

## Checked
On 2026-11-27 the pull matched the first Word-file import word for word for 159 of 161 SOGs. The other two were
deliberate: 2.9 (a repeated heading was not copied) and 3.1.22 (the staff roster with names and phone numbers was
left out). Images become `[Image omitted: see original page]`, embedded files and videos become
`[Embedded content omitted: see original page]`.

## Known limits
- SOGs that exist only as memos (for example 4.12.5, memo 2026-50) are not on the section pages and are not pulled.
- A new SOG added to a section page is not picked up until its number is added to the list.
- Group introductions (the text under a group heading such as "4.1 General Apparatus Response Safety") are placed at
  the start of the first SOG in that group, as in the first import.
