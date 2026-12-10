import datetime
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from hubconnect.auth import SESSION_KEY
from sop import services
from sop.models import Package, SignOff, Sop
from sop.testutils import NUMBERING, STYLES, make_docx, make_person, para, published_sop, section


def login(client, person):
    session = client.session
    session[SESSION_KEY] = person.employee_id
    session.save()


def hub_ok(allowed=True):
    return mock.patch("sop.services.check_access", return_value={"allowed": allowed, "reason": "test"})


class AccessTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)
        self.ff = make_person("900002", "Fran", "Fire")

    def test_anonymous_is_sent_to_sign_in(self):
        for name in ("home", "search", "my_signoffs", "sections", "admin_sops"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/signin/", r["Location"])

    def test_reader_cannot_open_manage_pages(self):
        login(self.client, self.ff)
        for name in ("admin_sops", "admin_new", "admin_import", "admin_report_pick", "admin_sections",
                     "admin_packages", "admin_synonyms", "admin_activity"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_administrator_can_open_manage_pages(self):
        login(self.client, self.admin)
        for name in ("admin_sops", "admin_new", "admin_import", "admin_report_pick", "admin_sections",
                     "admin_packages", "admin_synonyms", "admin_activity"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_person_who_is_no_longer_active_is_signed_out(self):
        login(self.client, self.ff)
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        self.ff.status = "separated"
        self.ff.save()
        self.assertEqual(self.client.get(reverse("home")).status_code, 302)

    def test_person_the_hub_no_longer_allows_is_signed_out(self):
        login(self.client, self.ff)
        self.ff.may_use_app = False
        self.ff.save()
        self.assertEqual(self.client.get(reverse("home")).status_code, 302)

    def test_post_only_routes_refuse_get(self):
        login(self.client, self.ff)
        sop = published_sop(self.admin)
        self.assertEqual(self.client.get(reverse("sign", kwargs={"number": sop.number})).status_code, 405)


class ReaderTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)
        self.ff = make_person("900002", "Fran", "Fire")
        login(self.client, self.ff)
        self.sop = published_sop(self.admin, "Rapid Intervention Crew", old_numbers=["4.2.10"], requires_signoff=True,
                                 due_date=datetime.date(2026, 12, 5))

    def test_home_shows_sign_off_tile_and_recent(self):
        r = self.client.get(reverse("home"))
        self.assertContains(r, "Needs your sign-off")
        self.assertContains(r, "Rapid Intervention Crew")

    def test_reader_page(self):
        r = self.client.get(reverse("sop_detail", kwargs={"number": self.sop.number}))
        self.assertContains(r, "Rapid Intervention Crew")
        self.assertContains(r, "Purpose")
        self.assertContains(r, "I have read and understand")
        self.assertContains(r, "Formerly 4.2.10")

    def test_old_number_redirects_to_new_number(self):
        r = self.client.get(reverse("sop_detail", kwargs={"number": "4.2.10"}))
        self.assertRedirects(r, reverse("sop_detail", kwargs={"number": self.sop.number}))

    def test_draft_and_unknown_sops_are_404(self):
        draft = services.create_sop(self.admin, section(4), "Hidden draft")
        self.assertEqual(self.client.get(reverse("sop_detail", kwargs={"number": draft.number})).status_code, 404)
        self.assertEqual(self.client.get(reverse("sop_detail", kwargs={"number": "9.9"})).status_code, 404)

    def test_search_page_and_number_search(self):
        r = self.client.get(reverse("search"), {"q": "rapid"})
        self.assertContains(r, "Rapid Intervention Crew")
        r = self.client.get(reverse("search"), {"q": "4.2.10"})
        self.assertContains(r, "Formerly 4.2.10")
        r = self.client.get(reverse("search"), {"q": "zzzz"})
        self.assertContains(r, "No SOGs matched")

    def test_search_does_not_run_scripts_in_the_query(self):
        r = self.client.get(reverse("search"), {"q": "<script>alert(1)</script>"})
        self.assertNotContains(r, "<script>alert(1)</script>")

    def test_opening_an_sop_records_a_read_mark(self):
        self.client.get(reverse("sop_detail", kwargs={"number": self.sop.number}))
        from sop.models import ReadMark
        self.assertEqual(ReadMark.objects.filter(employee_id="900002").count(), 1)

    def test_sign_flow(self):
        url = reverse("sign", kwargs={"number": self.sop.number})
        r = self.client.post(url, {})  # box not checked
        self.assertEqual(SignOff.objects.count(), 0)
        with hub_ok():
            r = self.client.post(url, {"understood": "yes"})
        self.assertEqual(SignOff.objects.count(), 1)
        self.assertEqual(r.status_code, 302)
        r = self.client.get(r["Location"])
        self.assertContains(r, "Signed")
        r = self.client.get(reverse("my_signoffs") + "?tab=signed")
        self.assertContains(r, "Rapid Intervention Crew")

    def test_sign_refused_when_hub_unavailable(self):
        with hub_ok(False):
            r = self.client.post(reverse("sign", kwargs={"number": self.sop.number}), {"understood": "yes"}, follow=True)
        self.assertEqual(SignOff.objects.count(), 0)
        self.assertContains(r, "could not be confirmed")

    def test_someone_cannot_see_another_persons_signed_confirmation(self):
        other = make_person("900003", "Otto", "Other")
        from sop.models import SignOffAssignment
        SignOffAssignment.objects.create(version=self.sop.published_version, employee_id="900003")
        with hub_ok():
            services.sign(other, self.sop.published_version)
        r = self.client.get(reverse("signed", kwargs={"version_id": self.sop.published_version.pk}))
        self.assertEqual(r.status_code, 404)

    def test_earlier_version_is_viewable_and_labelled(self):
        from sop.testutils import revise_and_publish
        revise_and_publish(self.admin, self.sop, "<h2>New</h2><p>Brand new text.</p>")
        r = self.client.get(reverse("sop_version", kwargs={"number": self.sop.number, "vnum": 1}))
        self.assertContains(r, "earlier version")
        self.assertNotContains(r, "I have read and understand")

    def test_retired_sop_is_labelled(self):
        services.retire(self.admin, self.sop)
        r = self.client.get(reverse("sop_detail", kwargs={"number": self.sop.number}))
        self.assertContains(r, "retired")

    def test_package_pages(self):
        package = Package.objects.create(name="Starting package")
        services.set_package_items(self.admin, package, [self.sop.pk])
        r = self.client.get(reverse("package_detail", kwargs={"pk": package.pk}))
        self.assertContains(r, "Starting package")
        self.client.get(reverse("sop_detail", kwargs={"number": self.sop.number}))
        with hub_ok():
            self.client.post(reverse("package_sign", kwargs={"pk": package.pk}), {"understood": "yes"})
        self.assertTrue(SignOff.objects.filter(employee_id="900002").exists())

    def test_sections_pages(self):
        self.assertContains(self.client.get(reverse("sections")), "Rapid Intervention Crew")
        self.assertContains(self.client.get(reverse("section_detail", kwargs={"number": 4})), "Rapid Intervention Crew")


class AdminFlowTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)
        login(self.client, self.admin)
        section(4)

    def test_create_edit_publish_through_the_pages(self):
        r = self.client.post(reverse("admin_new"), {"section": "4", "title": "Hose Operations",
                                                    "effective_date": "2026-11-01", "old_numbers": "4.8.1"})
        sop = Sop.objects.get(title="Hose Operations")
        self.assertRedirects(r, reverse("admin_edit", kwargs={"sop_id": sop.pk}))
        url = reverse("admin_edit", kwargs={"sop_id": sop.pk})
        self.assertContains(self.client.get(url), "Publish settings")
        r = self.client.post(url, {"action": "publish", "title": "Hose Operations", "old_numbers": "4.8.1",
                                   "body": "<h2>Purpose</h2><p>Sample.</p><script>x()</script>",
                                   "effective_date": "2026-11-01", "requires_signoff": "on", "due_date": "2026-12-05"})
        self.assertRedirects(r, reverse("sop_detail", kwargs={"number": sop.number}))
        sop.refresh_from_db()
        self.assertEqual(sop.status, "published")
        self.assertNotIn("script", sop.published_version.body)
        self.assertTrue(sop.published_version.requires_signoff)

    def test_publish_error_is_shown_not_crashed(self):
        sop = services.create_sop(self.admin, section(4), "Empty one")
        r = self.client.post(reverse("admin_edit", kwargs={"sop_id": sop.pk}),
                             {"action": "publish", "title": "Empty one", "body": ""})
        self.assertContains(r, "no text yet")

    def test_bad_date_is_shown_not_crashed(self):
        sop = services.create_sop(self.admin, section(4), "Dates")
        r = self.client.post(reverse("admin_edit", kwargs={"sop_id": sop.pk}),
                             {"action": "save", "title": "Dates", "body": "<p>x</p>", "effective_date": "13/45/2026"})
        self.assertContains(r, "not a date")

    def test_revise_and_retire(self):
        sop = published_sop(self.admin)
        url = reverse("admin_edit", kwargs={"sop_id": sop.pk})
        self.client.post(url, {"action": "revise"})
        self.assertIsNotNone(sop.draft_version)
        sop2 = published_sop(self.admin, "To retire")
        self.client.post(reverse("admin_retire", kwargs={"sop_id": sop2.pk}), {"reason": "old"})
        sop2.refresh_from_db()
        self.assertEqual(sop2.status, "retired")

    def test_import_page_with_files(self):
        docx = make_docx(para("Purpose", "Heading1") + para("Text."), STYLES, NUMBERING)
        r = self.client.post(reverse("admin_import"), {"section": "4", "files": [
            SimpleUploadedFile("4.2.10 Rapid Intervention Crew.docx", docx),
            SimpleUploadedFile("Notes.txt", b"Plain notes."),
            SimpleUploadedFile("Scan.pdf", b"%PDF-1.4"),
        ]})
        self.assertEqual(Sop.objects.count(), 2)
        self.assertContains(r, "Rapid Intervention Crew")
        self.assertContains(r, "Scan.pdf")
        self.assertContains(r, "PDF files cannot be read")

    def test_import_keeps_the_numbers_in_the_file_names(self):
        names = ["2.1.10 Tenth.txt", "2.1.2 Second.txt", "2.1.1 First.txt", "Unnumbered.txt"]
        self.client.post(reverse("admin_import"), {"section": "2", "files": [
            SimpleUploadedFile(n, b"Some text.") for n in names]})
        self.assertEqual([s.draft_version.title for s in Sop.objects.all()],   # natural order: 2.1.2 before 2.1.10
                         ["First", "Second", "Tenth", "Unnumbered"])
        self.assertEqual(list(Sop.objects.values_list("number", flat=True)), ["2.1.1", "2.1.2", "2.1.10", "2.4"])

    def test_new_sog_keeps_a_typed_current_number(self):
        r = self.client.post(reverse("admin_new"), {"section": "3", "title": "Fictional Work Schedule",
                                                    "number": "3.1.22"}, follow=True)
        self.assertContains(r, "Created SOG 3.1.22")
        r = self.client.post(reverse("admin_new"), {"section": "3", "title": "Again", "number": "3.1.22"})
        self.assertContains(r, "already used")
        r = self.client.post(reverse("admin_new"), {"section": "3", "title": "Wrong", "number": "4.1"})
        self.assertContains(r, "does not start with the section number")

    def test_whole_folder_import_detects_sections_orders_globally_and_is_repeatable(self):
        files = lambda: [SimpleUploadedFile(n, b"Text for " + n.encode()) for n in
                         ["5.1.1 Five.txt", "2.1.10 Ten.txt", "2.1.2 Two.txt", ".DS_Store"]]
        self.client.post(reverse("admin_import"), {"section": "auto", "files": files()})
        self.assertEqual(sorted(Sop.objects.values_list("number", flat=True)), ["2.1.10", "2.1.2", "5.1.1"])
        self.assertEqual(Sop.objects.get(number="2.1.2").draft_version.title, "Two")
        r = self.client.post(reverse("admin_import"), {"section": "auto", "files": files()})
        self.assertEqual(Sop.objects.count(), 3)                  # nothing duplicated
        self.assertContains(r, "3 unchanged")

    def test_load_text_from_file_into_draft(self):
        sop = services.create_sop(self.admin, section(4), "Mine")
        r = self.client.post(reverse("admin_edit", kwargs={"sop_id": sop.pk}),
                             {"action": "import_file", "file": SimpleUploadedFile("a.txt", b"Loaded text")}, follow=True)
        self.assertContains(r, "Text loaded")
        self.assertIn("Loaded text", sop.draft_version.body)

    def test_report_page_and_csv(self):
        ff = make_person("900002", "Fran", "Fire")
        sop = published_sop(self.admin, requires_signoff=True, due_date=datetime.date(2030, 1, 1))
        version = sop.published_version
        with hub_ok():
            services.sign(ff, version)
        r = self.client.get(reverse("admin_report", kwargs={"version_id": version.pk}))
        self.assertContains(r, "Sign-off report")
        r = self.client.get(reverse("admin_report", kwargs={"version_id": version.pk}) + "?format=csv")
        self.assertEqual(r["Content-Type"], "text/csv")
        self.assertIn("Fran Fire", r.content.decode())
        self.assertIn("Signed", r.content.decode())

    def test_sections_synonyms_packages_pages_save(self):
        self.client.post(reverse("admin_sections"), {"name_4": "Fire Suppression"})
        self.assertEqual(section(4).label, "Fire Suppression")
        self.client.post(reverse("admin_synonyms"), {"entries": "RIC = rapid intervention crew"})
        sop = published_sop(self.admin, "Sample")
        self.client.post(reverse("admin_packages"), {"name": "Starting package"})
        package = Package.objects.get()
        self.client.post(reverse("admin_package", kwargs={"pk": package.pk}),
                         {"name": "Starting package", "active": "on", "sops": [str(sop.pk)]})
        self.assertEqual(package.items.count(), 1)
        self.assertContains(self.client.get(reverse("admin_activity")), "package-updated")
