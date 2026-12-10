# Morning guide: start, upload, check

Written 2026-11-25 for Scott Pourciau. This runs on your Mac only. It uses fictional test people and nothing is online.

## 1. Start it

Open Terminal and run:

```bash
cd ~/Projects/brfd-sop-module && ./run-dev.sh
```

Then open http://localhost:8000/ and pick **Alex Adminson** (the fictional test administrator). Stop it with Control-C.

The database is clean: 10 fictional people, 6 empty sections, no SOGs.

## 2. Upload your SOGs

1. Click **Manage**, then **Import files**.
2. Pick the section, then choose your files. Word (.docx), HTML, and plain text work. You can pick up to 40 at once.
3. **Start each file name with the SOG's current number.** A file named `4.2.10 Rapid Intervention Crew.docx` becomes SOG 4.2.10 titled "Rapid Intervention Crew". Phase 1 keeps the department's current numbers (decision 2026-12-10). Importing the same file again updates that SOG instead of making a copy.
4. Every file becomes a **draft**. Nothing is visible to readers yet.
5. Open each draft with **Review**. Check the text, fix anything in the editor, set the effective date, then press **Publish**.

What the Word import keeps: headings, paragraphs, bold, italic, underline, links, bullet and numbered lists, and tables. What it leaves out: pictures, text boxes, headers, footers, and footnotes. The page tells you when pictures were skipped.

Heading 1 in Word becomes a main part (the "On this page" list). Heading 2 and 3 become smaller headings.

**PDF files cannot be read yet.** Open the PDF in Word and save it as .docx, or paste the text into the editor. Old .doc files need Save As .docx.

## 3. Other things to try

- **Sign-off:** when you publish, check "Requires sign-off" and set a due date. Choose who signs (everyone by default). Sign in as another test person (use Sign out, then pick them) and sign it.
- **Starting package:** Manage, Packages, create one, tick the SOGs. People open each SOG, then confirm once for all of them.
- **Reports:** Manage, Sign-off reports. Group by station, shift, division, or rank. Export a spreadsheet.
- **Section names:** Manage, Section names. Type the real names for Sections 1 to 6.
- **Search words:** Manage, Search words. Example: `RIC = rapid intervention crew`.
- **New version:** open a published SOG in Manage and press "Start a new version". The old version stays viewable as an earlier version. Add a "what changed" note.
- **Print or PDF:** open any SOG and press Print or PDF. In the print window, choose **Save as PDF** to make a PDF. The printed page has the BRFD letterhead, number box, revision history, and approval line.
- **Text size:** the A- and A+ buttons in the header.

## 4. Where your uploads live

Everything you upload is saved in `db.sqlite3` in the project folder. Git ignores it, so it never goes online. Copy that file somewhere safe if you want a backup. Deleting it starts over with a clean database.

## 5. What is not finished

| Item | Why | What is needed |
|---|---|---|
| Real sign-in through the Hub | Code is built (Authlib). Not tried against the real Hub. | The app registered in the Hub admin (`STATUS.md`) |
| Real roster | Comes from the Hub through the same connection | Same as above. `python manage.py pull_roster` is ready. |
| Server-made PDF | Built (PDF button on each SOG). | Look at a few real SOGs before you rely on it. |
| Hosting | Render and Neon, with City-Parish IT confirmation | Your go-ahead |
| Email reminders | Not in v1 | Later |

The test sign-in page works only on your computer with DEBUG on. On a server it shows "Sign-in is being set up" and nobody gets in, until the Hub sign-in is built.

## 6. If something looks wrong

- Run the tests: `cd ~/Projects/brfd-sop-module && source .venv/bin/activate && DJANGO_DEBUG=true python manage.py test`. All 156 passed when I finished.
- Tell me what you did and what you saw. Nothing is committed to Git, so nothing is lost either way.
