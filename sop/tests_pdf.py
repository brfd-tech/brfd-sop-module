from django.test import TestCase
from django.urls import reverse

from hubconnect.auth import SESSION_KEY
from sop import pdf, services
from sop.testutils import make_person, published_sop, revise_and_publish


def sign_in_as(client, person):
    session = client.session
    session[SESSION_KEY] = person.employee_id
    session.save()


RICH = ("<h2>Purpose</h2><p>Use <strong>bold</strong>, <em>italic</em> &amp; <a href='https://example.org'>links</a>.</p>"
        "<h3>Steps</h3><ol><li>First</li><li>Second<ul><li>Nested</li></ul></li></ol>"
        "<table><thead><tr><th>Unit</th><th>Role</th></tr></thead><tbody><tr><td>E 1</td><td>Attack</td></tr></tbody></table>"
        "<blockquote>Quoted</blockquote>")


class PdfTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", admin=True)
        self.reader = make_person("900002")

    def test_rich_html_builds_flowables(self):
        self.assertGreater(len(pdf.body_flowables(RICH)), 3)
        self.assertEqual(pdf.body_flowables(""), [])

    def test_pdf_download(self):
        sop = published_sop(self.admin, "Rapid Intervention Crew", body=RICH, old_numbers=["4.2.10"])
        sign_in_as(self.client, self.reader)
        r = self.client.get(reverse("sop_pdf", args=[sop.number]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertIn(f"BRFD-SOG-{sop.number}", r["Content-Disposition"])

    def test_earlier_version_pdf(self):
        sop = published_sop(self.admin, "Old Thing")
        revise_and_publish(self.admin, sop, "<h2>New</h2><p>Changed text.</p>")
        sign_in_as(self.client, self.reader)
        r = self.client.get(reverse("sop_version_pdf", args=[sop.number, 1]))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"%PDF"))

    def test_draft_only_sop_is_not_available(self):
        sop = services.create_sop(self.admin, __import__("sop.testutils", fromlist=["section"]).section(4), "Draft only")
        sign_in_as(self.client, self.reader)
        self.assertEqual(self.client.get(reverse("sop_pdf", args=[sop.number])).status_code, 404)

    def test_requires_sign_in(self):
        sop = published_sop(self.admin, "Needs Login")
        r = self.client.get(reverse("sop_pdf", args=[sop.number]))
        self.assertNotEqual(r.status_code, 200)

    def test_unusual_characters_do_not_crash(self):
        sop = published_sop(self.admin, "Odd <Title> & more", body="<h2>A &lt;b&gt;</h2><p>café – “quote” 中</p>")
        sign_in_as(self.client, self.reader)
        self.assertEqual(self.client.get(reverse("sop_pdf", args=[sop.number])).status_code, 200)
