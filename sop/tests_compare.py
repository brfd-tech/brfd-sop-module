"""Compare versions (redline view). Fictional data only."""
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from sop import services
from sop.compare import compare
from sop.testutils import make_person, published_sop, revise_and_publish
from sop.tests_views import login


class CompareTextTests(SimpleTestCase):
    def test_changed_words_are_marked_and_kept(self):
        r = compare("<p>Crews shall wear SCBA.</p>", "<p>All crews shall wear SCBA.</p>")
        self.assertEqual(r["changed"], 1)
        self.assertIn('<del class="rl-del">Crews</del>', r["rows"][0]["html"])
        self.assertIn('<ins class="rl-ins">All crews</ins>', r["rows"][0]["html"])

    def test_added_and_removed_paragraphs(self):
        r = compare("<p>One.</p><p>Two.</p>", "<p>One.</p><p>Three is new and longer than before.</p><p>Four.</p>")
        kinds = [row["kind"] for row in r["rows"]]
        self.assertEqual(kinds[0], "same")
        self.assertEqual(r["changed"] + r["added"] + r["removed"], 2)

    def test_removed_text_is_never_dropped(self):
        r = compare("<p>Keep.</p><p>Delete me.</p>", "<p>Keep.</p>")
        self.assertEqual(r["removed"], 1)
        self.assertIn("Delete me.", r["rows"][1]["html"])

    def test_formatting_only_is_not_a_change(self):
        r = compare("<p>Same <strong>words</strong>.</p>", "<p>Same words.</p>")
        self.assertEqual((r["changed"], r["added"], r["removed"]), (0, 0, 0))

    def test_text_is_escaped(self):
        r = compare("<p>a &lt;b&gt;</p>", "<p>a &lt;script&gt;</p>")
        self.assertNotIn("<script>", "".join(row["html"] for row in r["rows"]))


class CompareViewTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)
        self.ff = make_person("900002", "Fran", "Fire")
        self.sop = published_sop(self.admin, "Fictional Hose Testing", body="<p>Test hose yearly.</p>")
        revise_and_publish(self.admin, self.sop, "<p>Test hose every six months.</p>", note="Shorter interval")

    def test_reader_sees_what_changed(self):
        login(self.client, self.ff)
        r = self.client.get(reverse("sop_compare", kwargs={"number": self.sop.number}))
        self.assertContains(r, "Shorter interval")
        self.assertContains(r, '<del class="rl-del">yearly.</del>', html=False)
        self.assertContains(r, "every six months.")

    def test_reader_cannot_see_a_draft(self):
        draft = services.start_revision(self.admin, self.sop)
        services.save_draft(self.admin, draft, title=self.sop.title, body="<p>Secret draft words.</p>", change_note="x")
        login(self.client, self.ff)
        r = self.client.get(reverse("sop_compare", kwargs={"number": self.sop.number}) + "?to=draft")
        self.assertNotContains(r, "Secret draft words")

    def test_admin_compares_draft_before_publishing(self):
        draft = services.start_revision(self.admin, self.sop)
        services.save_draft(self.admin, draft, title=self.sop.title, body="<p>Test hose every three months.</p>",
                            change_note="Even shorter")
        login(self.client, self.admin)
        r = self.client.get(reverse("sop_compare", kwargs={"number": self.sop.number}) + "?to=draft")
        self.assertContains(r, "draft, not published")
        self.assertContains(r, "three")

    def test_single_version_has_nothing_to_compare(self):
        one = published_sop(self.admin, "Fictional Only Once", number_section=5)
        login(self.client, self.ff)
        r = self.client.get(reverse("sop_compare", kwargs={"number": one.number}))
        self.assertEqual(r.status_code, 404)

    def test_reader_page_links_to_compare(self):
        login(self.client, self.ff)
        r = self.client.get(reverse("sop_detail", kwargs={"number": self.sop.number}))
        self.assertContains(r, "See what changed")
