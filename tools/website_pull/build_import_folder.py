#!/usr/bin/env python3
"""Turn sog_pull.json (made by pull_sog_pages.js) into one HTML file per SOG for the module's Import page.

Standard library only. Reads one JSON file, writes files, sends nothing anywhere.

    python3 tools/website_pull/build_import_folder.py sog_pull.json "SOG Pull" [--allow 3.1.22 ...]

Output:
    <out>/Section 1 ... Section 6/<old number> <title>.html     files to import
    <out>/_needs-review/<old number> <title>.html               SOGs with phone numbers (see below)
    <out>/pull_report.csv                                       one line per SOG

Safety rule: a SOG whose text contains a phone number is NOT put in the import folders. It goes to
_needs-review so that a person decides first (the 3.1.22 staff roster is an example of text that
should not be imported). Use --allow NUMBER for each one that has been checked and is fine.
"""
import argparse
import csv
import html
import json
import os
import re
import sys

BAD_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]+')


def safe_title(title):
    cleaned = BAD_FILENAME_CHARS.sub("-", title).strip(" .-")
    return re.sub(r"\s+", " ", cleaned) or "Untitled"


def shift_headings(body, level):
    """Make the SOG's own sub-headings the main parts: its first heading level becomes <h2>.

    The module splits a SOG into its "On this page" parts at <h2>. On the website a SOG sits at <h3> and its
    parts at <h4>, so every heading moves up by (level - 1), but never above h2 or below h4.
    """
    def move(match):
        slash, n = match.group(1), int(match.group(2))
        return f"<{slash}h{max(2, min(4, n - level + 1))}"
    return re.sub(r"<(/?)h([1-6])\b", move, body, flags=re.IGNORECASE)


def build(pull, out_dir, allow=(), skip=()):
    os.makedirs(out_dir, exist_ok=True)
    rows = []
    for sog in sorted(pull["sogs"], key=lambda s: [int(x) for x in s["number"].split(".")]):
        number, title = sog["number"], sog["title"]
        status = "import"
        if number in skip:
            status = "skipped (asked to skip)"
        elif sog.get("phoneNumbers", 0) and number not in allow:
            status = "needs review: contains phone numbers"
        folder = f"Section {sog['section']}" if status == "import" else "_needs-review"
        if status == "import" or status.startswith("needs review"):
            body = shift_headings(sog["html"], sog.get("level", 3))
            document = (f"<!doctype html><html><head><meta charset=\"utf-8\"><title>{html.escape(title)}</title></head>"
                        f"<body>{body}</body></html>")
            os.makedirs(os.path.join(out_dir, folder), exist_ok=True)
            with open(os.path.join(out_dir, folder, f"{number} {safe_title(title)}.html"), "w", encoding="utf-8") as f:
                f.write(document)
        rows.append({"number": number, "title": title, "section": sog["section"], "characters": sog["chars"],
                     "images_omitted": sog.get("images", 0), "embeds_omitted": sog.get("embeds", 0),
                     "phone_numbers": sog.get("phoneNumbers", 0), "status": status})
    with open(os.path.join(out_dir, "pull_report.csv"), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["number"])
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pull_json")
    parser.add_argument("out_dir")
    parser.add_argument("--allow", nargs="*", default=[], help="SOG numbers with phone numbers that were checked")
    parser.add_argument("--skip", nargs="*", default=[], help="SOG numbers not to write at all")
    args = parser.parse_args(argv)
    with open(args.pull_json, encoding="utf-8") as f:
        pull = json.load(f)
    rows = build(pull, args.out_dir, set(args.allow), set(args.skip))
    ready = sum(r["status"] == "import" for r in rows)
    review = [r["number"] for r in rows if r["status"].startswith("needs review")]
    print(f"{len(rows)} SOGs: {ready} ready to import, {len(review)} need review {review}")
    if pull.get("missing"):
        print("Not found on the website:", pull["missing"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
