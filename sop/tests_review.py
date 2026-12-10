"""Review cycle and related memos. Fictional data only."""
import datetime

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from sop import services
from sop.services import RuleError, add_months
from sop.testutils import make_person, published_sop, section
from sop.tests_views import login


class AddMonthsTests(SimpleTestCase):
    def test_add_months(self):
        self.assertEqual(add_months(datetime.date(2026, 1, 31), 1), datetime.date(2026, 2, 28))
        self.assertEqual(add_months(datetime.date(2026, 12, 10), 12), datetime.date(2027, 12, 10))
        self.assertEqual(add_months(datetime.date(2028, 2, 29), 12), datetime.date(2029, 2, 28))


class ReviewTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)

    @override_settings(REVIEW_MONTHS=12)
    def test_first_publish_sets_next_review_from_effective_date(self):
        sop = services.create_sop(self.admin, section(4), "Fictional Ladder Checks",
                                  effective_date=datetime.date(2026, 3, 1))
        services.save_draft(self.admin, sop.draft_version, title=sop.title, body="<p>Text.</p>",
                            effective_date=datetime.date(2026, 3, 1))
        services.publish(self.admin, sop.draft_version)
        sop.refresh_from_db()
        self.assertEqual(sop.review_due, datetime.date(2027, 3, 1))

    def test_existing_review_date_is_kept_on_publish(self):
        sop = services.create_sop(self.admin, section(4), "Fictional Pump Checks")
        services.set_review_details(self.admin, sop, "Training Division", datetime.date(2030, 1, 1))
        services.save_draft(self.admin, sop.draft_version, title=sop.title, body="<p>Text.</p>")
        services.publish(self.admin, sop.draft_version)
        sop.refresh_from_db()
        self.assertEqual(sop.review_due, datetime.date(2030, 1, 1))
        self.assertEqual(sop.owner, "Training Division")

    @override_settings(REVIEW_MONTHS=24)
    def test_record_review_moves_the_next_date(self):
        sop = published_sop(self.admin, "Fictional Hose")
        services.mark_reviewed(self.admin, sop, datetime.date(2026, 6, 1))
        sop.refresh_from_db()
        self.assertEqual(sop.last_reviewed, datetime.date(2026, 6, 1))
        self.assertEqual(sop.review_due, datetime.date(2028, 6, 1))

    def test_reviews_due_lists_overdue_and_soon_only(self):
        soon = published_sop(self.admin, "Fictional Soon")
        later = published_sop(self.admin, "Fictional Later")
        services.set_review_details(self.admin, soon, "", datetime.date(2000, 1, 1))
        services.set_review_details(self.admin, later, "", datetime.date(2100, 1, 1))
        self.assertEqual(list(services.reviews_due()), [soon])


class MemoTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)
        self.ff = make_person("900002", "Fran", "Fire")
        self.sop = published_sop(self.admin, "Fictional Device")

    def test_link_and_show_memo(self):
        services.add_memo(self.admin, self.sop, "2099-01", "Fictional change", datetime.date(2099, 1, 2),
                          "https://example.com/memo.pdf")
        login(self.client, self.ff)
        r = self.client.get(reverse("sop_detail", kwargs={"number": self.sop.number}))
        self.assertContains(r, "Related memos")
        self.assertContains(r, "2099-01")
        self.assertContains(r, "https://example.com/memo.pdf")

    def test_memo_rules(self):
        with self.assertRaises(RuleError):
            services.add_memo(self.admin, self.sop, "")
        with self.assertRaises(RuleError):
            services.add_memo(self.admin, self.sop, "2099-02", url="javascript:alert(1)")
        services.add_memo(self.admin, self.sop, "2099-03")
        with self.assertRaises(RuleError):
            services.add_memo(self.admin, self.sop, "2099-03")

    def test_admin_page_adds_and_removes_memo_and_review(self):
        login(self.client, self.admin)
        url = reverse("admin_edit", kwargs={"sop_id": self.sop.pk})
        r = self.client.post(url, {"action": "add_memo", "memo_number": "2099-04", "memo_title": "Fictional"},
                             follow=True)
        self.assertContains(r, "Memo linked")
        memo = self.sop.memos.get()
        r = self.client.post(url, {"action": "remove_memo", "memo_id": memo.pk}, follow=True)
        self.assertContains(r, "Memo link removed")
        r = self.client.post(url, {"action": "review_details", "owner": "Fictional Division",
                                   "review_due": "2001-01-01"}, follow=True)
        self.assertContains(r, "Review details saved")
        r = self.client.get(reverse("admin_sops") + "?status=review")
        self.assertContains(r, "Fictional Device")

    def test_reader_cannot_change_memos(self):
        login(self.client, self.ff)
        r = self.client.post(reverse("admin_edit", kwargs={"sop_id": self.sop.pk}),
                             {"action": "add_memo", "memo_number": "2099-05"})
        self.assertNotEqual(r.status_code, 200)
        self.assertFalse(self.sop.memos.exists())
