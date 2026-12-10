import io
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase

from sop import fileimport, services
from sop.models import Sop
from sop.services import RuleError
from sop.testutils import NUMBERING, STYLES, make_docx, make_person, para, section


class FilenameTests(SimpleTestCase):
    def test_leading_number_becomes_old_number(self):
        self.assertEqual(fileimport.split_filename("4.2.10 Rapid Intervention Crew.docx"), ("4.2.10", "Rapid Intervention Crew"))
        self.assertEqual(fileimport.split_filename("4.2.10_Rapid_Intervention.docx"), ("4.2.10", "Rapid Intervention"))

    def test_no_number(self):
        self.assertEqual(fileimport.split_filename("Hose Operations.docx"), (None, "Hose Operations"))

    def test_path_is_stripped(self):
        self.assertEqual(fileimport.split_filename("C:\\docs\\Hose.docx"), (None, "Hose"))


class DocxTests(SimpleTestCase):
    def convert(self, body):
        return fileimport.docx_to_html(make_docx(body, STYLES, NUMBERING))

    def test_headings_paragraphs_and_bold(self):
        c = self.convert(para("Purpose", "Heading1") + para("Plain text.") + para("Strong text", bold=True)
                         + para("Sub", "Heading2"))
        self.assertIn("<h2>Purpose</h2>", c.html)
        self.assertIn("<p>Plain text.</p>", c.html)
        self.assertIn("<strong>Strong text</strong>", c.html)
        self.assertIn("<h3>Sub</h3>", c.html)

    def test_title_style_becomes_title_hint(self):
        c = self.convert(para("My SOG Title", "Title") + para("Body text"))
        self.assertEqual(c.title, "My SOG Title")
        self.assertNotIn("My SOG Title", c.html)

    def test_bullet_and_numbered_lists(self):
        c = self.convert(para("a", num=("1", "0")) + para("b", num=("1", "0")) + para("Between")
                         + para("one", num=("2", "0")) + para("two", num=("2", "0")))
        self.assertIn("<ul><li>a</li><li>b</li></ul>", c.html)
        self.assertIn("<ol><li>one</li><li>two</li></ol>", c.html)

    def test_nested_list(self):
        c = self.convert(para("top", num=("1", "0")) + para("child", num=("1", "1")) + para("top2", num=("1", "0")))
        self.assertIn("<ul><li>top<ul><li>child</li></ul></li><li>top2</li></ul>", c.html)

    def test_table(self):
        tbl = ('<w:tbl><w:tblPr><w:tblLook w:firstRow="1"/></w:tblPr>'
               '<w:tr><w:tc><w:p><w:r><w:t>H1</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>H2</w:t></w:r></w:p></w:tc></w:tr>'
               '<w:tr><w:tc><w:p><w:r><w:t>a</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>b</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
        c = self.convert(para("Intro") + tbl)
        self.assertIn("<th>H1</th><th>H2</th>", c.html)
        self.assertIn("<td>a</td><td>b</td>", c.html)

    def test_images_are_counted_in_notes(self):
        drawing = '<w:p><w:r><w:drawing/></w:r><w:r><w:t>Text</w:t></w:r></w:p>'
        c = self.convert(drawing)
        self.assertTrue(any("not imported" in n for n in c.notes))

    def test_script_text_in_word_is_just_escaped_text(self):
        c = self.convert(para("&lt;script&gt;alert(1)&lt;/script&gt;"))
        from sop import text
        self.assertNotIn("<script", text.sanitize(c.html))

    def test_not_a_docx(self):
        with self.assertRaises(fileimport.FileImportError):
            fileimport.docx_to_html(b"not a zip")

    def test_zip_without_document_xml(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("hello.txt", "hi")
        with self.assertRaises(fileimport.FileImportError):
            fileimport.docx_to_html(buf.getvalue())

    def test_oversized_xml_is_refused(self):
        old = fileimport.MAX_XML_BYTES
        fileimport.MAX_XML_BYTES = 100
        try:
            with self.assertRaises(fileimport.FileImportError):
                fileimport.docx_to_html(make_docx(para("x" * 500)))
        finally:
            fileimport.MAX_XML_BYTES = old

    def test_empty_document(self):
        with self.assertRaises(fileimport.FileImportError):
            fileimport.docx_to_html(make_docx(""))


class ConvertTests(SimpleTestCase):
    def test_text_file(self):
        c = fileimport.convert("a.txt", b"First paragraph.\nSecond line.\n\nNext paragraph & more.")
        self.assertEqual(c.html, "<p>First paragraph.<br>Second line.</p><p>Next paragraph &amp; more.</p>")

    def test_html_file_is_cleaned(self):
        c = fileimport.convert("a.html", b"<html><head><title>My Title</title></head><body><h1>Head</h1><script>x()</script><p onclick='y'>Hi</p></body></html>")
        self.assertEqual(c.title, "My Title")
        self.assertNotIn("script", c.html)
        self.assertNotIn("onclick", c.html)
        self.assertIn("<h2>Head</h2>", c.html)

    def test_pdf_and_doc_give_helpful_messages(self):
        with self.assertRaisesMessage(fileimport.FileImportError, "Word"):
            fileimport.convert("a.pdf", b"%PDF-1.4")
        with self.assertRaisesMessage(fileimport.FileImportError, ".docx"):
            fileimport.convert("a.doc", b"\xd0\xcf\x11\xe0")

    def test_unknown_type_empty_and_big(self):
        with self.assertRaises(fileimport.FileImportError):
            fileimport.convert("a.exe", b"MZ")
        with self.assertRaises(fileimport.FileImportError):
            fileimport.convert("a.txt", b"")
        with self.assertRaises(fileimport.FileImportError):
            fileimport.convert("a.txt", b"x" * (fileimport.MAX_UPLOAD_BYTES + 1))

    def test_cp1252_text(self):
        c = fileimport.convert("a.txt", "Caf\xe9".encode("cp1252"))
        self.assertIn("Café", c.html)


class ImportUploadTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)

    def upload(self, name, data):
        return SimpleUploadedFile(name, data)

    def test_docx_becomes_a_draft_with_its_current_number(self):
        data = make_docx(para("Purpose", "Heading1") + para("Text here."), STYLES, NUMBERING)
        result = services.import_upload(self.admin, section(4), self.upload("4.2.10 Rapid Intervention Crew.docx", data))
        sop = result["sop"]
        self.assertEqual(sop.status, "draft")
        self.assertEqual(sop.number, "4.2.10")              # current numbers are kept (decision 2026-12-10)
        self.assertEqual(sop.title, "Rapid Intervention Crew")
        self.assertFalse(sop.old_numbers.exists())
        self.assertIn("<h2>Purpose</h2>", sop.draft_version.body)

    def test_can_publish_an_imported_draft(self):
        data = make_docx(para("Purpose", "Heading1") + para("Text here."), STYLES, NUMBERING)
        sop = services.import_upload(self.admin, section(4), self.upload("Hose.docx", data))["sop"]
        services.publish(self.admin, sop.draft_version)
        sop.refresh_from_db()
        self.assertEqual(sop.status, "published")

    def test_bad_file_raises_rule_error_and_creates_nothing(self):
        from sop.models import Sop
        with self.assertRaises(RuleError):
            services.import_upload(self.admin, section(4), self.upload("x.pdf", b"%PDF"))
        self.assertEqual(Sop.objects.count(), 0)

    def test_same_old_number_and_same_text_is_unchanged_not_duplicated(self):
        from sop.models import Sop
        data = make_docx(para("Text here."), STYLES, NUMBERING)
        first = services.import_upload(self.admin, section(4), self.upload("4.2.10 One.docx", data))
        again = services.import_upload(self.admin, section(4), self.upload("4.2.10 One.docx", data))
        self.assertEqual((first["action"], again["action"]), ("created", "unchanged"))
        self.assertEqual(Sop.objects.count(), 1)

    def test_section_is_detected_from_the_number(self):
        data = make_docx(para("Text."), STYLES, NUMBERING)
        r = services.import_upload(self.admin, None, self.upload("5.1.3 Smoking.docx", data))
        self.assertEqual(r["sop"].number, "5.1.3")
        self.assertEqual(r["sop"].section.number, 5)

    def test_number_from_another_section_is_an_error(self):
        data = make_docx(para("Text."), STYLES, NUMBERING)
        with self.assertRaises(RuleError):
            services.import_upload(self.admin, section(4), self.upload("5.1.3 Smoking.docx", data))

    def test_reimport_matches_a_sog_kept_under_a_formerly_number(self):
        # A SOG made under the old numbering restart (4.1, Formerly 4.2.10) is still matched, not duplicated.
        sop = services.create_sop(self.admin, section(4), "Rapid", old_numbers=["4.2.10"])
        data = make_docx(para("Text."), STYLES, NUMBERING)
        r = services.import_upload(self.admin, None, self.upload("4.2.10 Rapid.docx", data))
        self.assertEqual(r["sop"].pk, sop.pk)
        self.assertEqual(Sop.objects.count(), 1)

    def test_no_number_and_no_section_is_an_error(self):
        data = make_docx(para("Text."), STYLES, NUMBERING)
        with self.assertRaises(RuleError):
            services.import_upload(self.admin, None, self.upload("Notes.docx", data))

    def test_changed_text_updates_an_existing_draft(self):
        a = make_docx(para("Old text."), STYLES, NUMBERING)
        b = make_docx(para("New text."), STYLES, NUMBERING)
        sop = services.import_upload(self.admin, None, self.upload("4.2.10 Rapid.docx", a))["sop"]
        r = services.import_upload(self.admin, None, self.upload("4.2.10 Rapid.docx", b))
        self.assertEqual(r["action"], "draft-updated")
        sop.refresh_from_db()
        self.assertIn("New text.", sop.draft_version.body)
        self.assertEqual(sop.versions.count(), 1)

    def test_changed_text_for_a_published_sog_opens_a_new_draft_version(self):
        a = make_docx(para("Old text."), STYLES, NUMBERING)
        b = make_docx(para("New text."), STYLES, NUMBERING)
        sop = services.import_upload(self.admin, None, self.upload("4.2.10 Rapid.docx", a))["sop"]
        services.publish(self.admin, sop.draft_version)
        r = services.import_upload(self.admin, None, self.upload("4.2.10 Rapid.docx", b))
        self.assertEqual(r["action"], "new-version")
        sop.refresh_from_db()
        self.assertIn("Old text.", sop.published_version.body)      # the published version is untouched
        self.assertIn("New text.", sop.draft_version.body)
        self.assertEqual(sop.draft_version.number, 2)
        # Running it again with the same file changes nothing more.
        again = services.import_upload(self.admin, None, self.upload("4.2.10 Rapid.docx", b))
        self.assertEqual(again["action"], "unchanged")
        self.assertEqual(sop.versions.count(), 2)

    def test_same_words_with_different_formatting_is_unchanged(self):
        # A refresh from another source formats the text differently. Only changed words count as a change.
        a = make_docx(para("Purpose", "Heading1") + para("Keep the hose dry."), STYLES, NUMBERING)
        sop = services.import_upload(self.admin, None, self.upload("4.2.10 Rapid.docx", a))["sop"]
        services.publish(self.admin, sop.draft_version)
        html = b"<html><title>Rapid</title><body><h3>PURPOSE</h3><p><strong>Keep</strong> the hose, dry!</p></body></html>"
        r = services.import_upload(self.admin, None, self.upload("4.2.10 Rapid.html", html))
        self.assertEqual(r["action"], "unchanged")
        sop.refresh_from_db()
        self.assertIsNone(sop.draft_version)

    def test_retired_sog_is_skipped(self):
        a = make_docx(para("Text."), STYLES, NUMBERING)
        sop = services.import_upload(self.admin, None, self.upload("4.2.10 Rapid.docx", a))["sop"]
        services.publish(self.admin, sop.draft_version)
        sop.refresh_from_db()
        services.retire(self.admin, sop, "old")
        r = services.import_upload(self.admin, None, self.upload("4.2.10 Rapid.docx",
                                                                   make_docx(para("Other."), STYLES, NUMBERING)))
        self.assertEqual(r["action"], "skipped")

    def test_import_into_draft_replaces_text(self):
        sop = services.create_sop(self.admin, section(4), "Mine")
        notes = services.import_into_draft(self.admin, sop.draft_version, self.upload("a.txt", b"New text"))
        sop.draft_version.refresh_from_db()
        self.assertIn("New text", sop.draft_version.body)
        self.assertEqual(notes, [])


class ImportOrderTests(SimpleTestCase):
    def test_numeric_order_not_alphabetical(self):
        names = ["2.1.10 A.docx", "2.1.2 B.docx", "2.1.1 C.docx", "2.10 D.docx", "2.9 E.docx", "z.docx", "a.docx"]
        ordered = sorted(names, key=fileimport.import_order_key)
        self.assertEqual(ordered, ["2.1.1 C.docx", "2.1.2 B.docx", "2.1.10 A.docx", "2.9 E.docx", "2.10 D.docx",
                                   "a.docx", "z.docx"])
