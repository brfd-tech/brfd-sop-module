import importlib.util
import os
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

BUILDER = Path(__file__).resolve().parent.parent / "tools" / "website_pull" / "build_import_folder.py"
spec = importlib.util.spec_from_file_location("build_import_folder", BUILDER)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def sog(number, title, html="<p>Text.</p>", level=3, phones=0, section=None):
    return {"number": number, "title": title, "html": html, "level": level, "phoneNumbers": phones,
            "section": section or int(number.split(".")[0]), "chars": len(html), "images": 0, "embeds": 0}


class BuilderTests(SimpleTestCase):
    def run_build(self, sogs, **kw):
        out = tempfile.mkdtemp()
        rows = builder.build({"sogs": sogs}, out, **kw)
        return out, rows

    def test_writes_one_html_file_per_sog_in_its_section_folder(self):
        out, rows = self.run_build([sog("2.4.2", "Holiday/Sick"), sog("5.1.1", "Driver's License Required")])
        self.assertTrue(os.path.exists(os.path.join(out, "Section 2", "2.4.2 Holiday-Sick.html")))
        self.assertTrue(os.path.exists(os.path.join(out, "Section 5", "5.1.1 Driver's License Required.html")))
        self.assertTrue(os.path.exists(os.path.join(out, "pull_report.csv")))
        self.assertEqual([r["status"] for r in rows], ["import", "import"])

    def test_sog_with_phone_numbers_is_held_for_review_until_allowed(self):
        out, rows = self.run_build([sog("3.1.22", "Communications", phones=8)])
        self.assertTrue(os.path.exists(os.path.join(out, "_needs-review", "3.1.22 Communications.html")))
        self.assertFalse(os.path.exists(os.path.join(out, "Section 3")))
        self.assertTrue(rows[0]["status"].startswith("needs review"))
        out, rows = self.run_build([sog("3.1.22", "Communications", phones=8)], allow={"3.1.22"})
        self.assertTrue(os.path.exists(os.path.join(out, "Section 3", "3.1.22 Communications.html")))

    def test_skip_writes_nothing(self):
        out, rows = self.run_build([sog("1.1", "Overview")], skip={"1.1"})
        self.assertFalse(os.path.exists(os.path.join(out, "Section 1")))
        self.assertIn("skipped", rows[0]["status"])

    def test_sub_headings_become_main_parts(self):
        body = "<h4>Purpose</h4><p>x</p><h5>Detail</h5><h6>Fine</h6>"
        self.assertEqual(builder.shift_headings(body, 3), "<h2>Purpose</h2><p>x</p><h3>Detail</h3><h4>Fine</h4>")
        self.assertEqual(builder.shift_headings("<h3>Part</h3><h4>Sub</h4>", 2), "<h2>Part</h2><h3>Sub</h3>")
        self.assertEqual(builder.shift_headings("<h4>Intro</h4>", 4), "<h2>Intro</h2>")

    def test_title_is_in_the_html_and_unsafe_filename_characters_are_removed(self):
        out, rows = self.run_build([sog("4.2.8", 'Multi-alarm/High Rise: "Level III"?')])
        files = os.listdir(os.path.join(out, "Section 4"))
        self.assertEqual(files, ["4.2.8 Multi-alarm-High Rise- -Level III.html"])
        content = open(os.path.join(out, "Section 4", files[0]), encoding="utf-8").read()
        self.assertIn("<title>Multi-alarm/High Rise: &quot;Level III&quot;?</title>", content)

    def test_numbers_are_ordered_numerically_in_the_report(self):
        out, rows = self.run_build([sog("2.1.10", "B"), sog("2.1.2", "A")])
        self.assertEqual([r["number"] for r in rows], ["2.1.2", "2.1.10"])
