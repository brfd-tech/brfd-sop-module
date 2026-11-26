import datetime
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from hubconnect.models import Person
from sop import services
from sop.models import (ActivityLog, OldNumber, Package, Part, ReadMark, SignOff, SignOffAssignment, Sop, Version)
from sop.services import AccessDenied, RuleError
from sop.testutils import make_person, published_sop, revise_and_publish, section


def hub_ok(allowed=True):
    return mock.patch("sop.services.check_access", return_value={"allowed": allowed, "reason": "test"})


class NumberingTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)

    def test_numbers_count_up_in_each_section(self):
        a = services.create_sop(self.admin, section(4), "One")
        b = services.create_sop(self.admin, section(4), "Two")
        c = services.create_sop(self.admin, section(5), "Other")
        self.assertEqual((a.number, b.number, c.number), ("4.1", "4.2", "5.1"))

    def test_retired_number_is_never_reused(self):
        sop = published_sop(self.admin, "One")
        services.retire(self.admin, sop)
        nxt = services.create_sop(self.admin, section(4), "Two")
        self.assertEqual(nxt.number, "4.2")
        with self.assertRaises(RuleError):
            services.create_sop(self.admin, section(4), "Dup", sequence=1)

    def test_old_number_belongs_to_one_sop(self):
        services.create_sop(self.admin, section(4), "One", old_numbers=["4.2.10"])
        with self.assertRaises(RuleError):
            services.create_sop(self.admin, section(4), "Two", old_numbers=["4.2.10"])

    def test_bad_old_number_is_rejected(self):
        with self.assertRaises(RuleError):
            services.create_sop(self.admin, section(4), "One", old_numbers=["bad number!"])

    def test_title_is_required(self):
        with self.assertRaises(RuleError):
            services.create_sop(self.admin, section(4), "   ")

    def test_set_old_numbers_replaces_the_list(self):
        sop = services.create_sop(self.admin, section(4), "One", old_numbers=["1.1", "1.2"])
        services.set_old_numbers(self.admin, sop, ["1.2", "1.3"])
        self.assertEqual(sorted(sop.old_numbers.values_list("number", flat=True)), ["1.2", "1.3"])


class PublishingTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)

    def test_publish_makes_parts_and_locks_the_version(self):
        sop = published_sop(self.admin)
        v = sop.published_version
        self.assertEqual([p.heading for p in v.parts.all()], ["Purpose", "Procedure"])
        v.body = "changed"
        with self.assertRaises(ValidationError):
            v.save()
        with self.assertRaises(ValidationError):
            v.delete()
        with self.assertRaises(ValidationError):
            Part.objects.create(version=v, order=9, heading="x")

    def test_cannot_publish_empty_text(self):
        sop = services.create_sop(self.admin, section(4), "Empty")
        with self.assertRaises(RuleError):
            services.publish(self.admin, sop.draft_version)

    def test_second_version_replaces_first_and_needs_a_note(self):
        sop = published_sop(self.admin)
        draft = services.start_revision(self.admin, sop)
        services.save_draft(self.admin, draft, title=sop.title, body="<h2>New</h2><p>Text</p>")
        with self.assertRaises(RuleError):
            services.publish(self.admin, draft)
        services.save_draft(self.admin, draft, title=sop.title, body="<h2>New</h2><p>Text</p>", change_note="Reworded")
        services.publish(self.admin, draft)
        sop.refresh_from_db()
        self.assertEqual(sop.published_version.number, 2)
        self.assertEqual(sop.versions.get(number=1).status, Version.SUPERSEDED)

    def test_only_one_published_and_one_draft_version_per_sop(self):
        sop = published_sop(self.admin)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Version.objects.create(sop=sop, number=9, title="x", status=Version.PUBLISHED)
        services.start_revision(self.admin, sop)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Version.objects.create(sop=sop, number=10, title="x", status=Version.DRAFT)

    def test_start_revision_copies_text_and_is_reused(self):
        sop = published_sop(self.admin)
        d1 = services.start_revision(self.admin, sop)
        d2 = services.start_revision(self.admin, sop)
        self.assertEqual(d1.pk, d2.pk)
        self.assertIn("Sample purpose text", d1.body)

    def test_editing_a_published_version_through_save_draft_is_refused(self):
        sop = published_sop(self.admin)
        with self.assertRaises(RuleError):
            services.save_draft(self.admin, sop.published_version, title="x", body="<p>x</p>")

    def test_script_in_body_is_removed_on_save(self):
        sop = services.create_sop(self.admin, section(4), "Safe")
        services.save_draft(self.admin, sop.draft_version, title="Safe", body="<p>ok</p><script>alert(1)</script>")
        self.assertNotIn("script", sop.draft_version.body)

    def test_retire_keeps_number_and_blocks_new_versions(self):
        sop = published_sop(self.admin)
        services.retire(self.admin, sop, "obsolete")
        sop.refresh_from_db()
        self.assertEqual(sop.status, Sop.RETIRED)
        with self.assertRaises(RuleError):
            services.start_revision(self.admin, sop)
        self.assertTrue(ActivityLog.objects.filter(action="retired", target=sop.number).exists())

    def test_actions_are_written_to_the_activity_log(self):
        published_sop(self.admin)
        actions = set(ActivityLog.objects.values_list("action", flat=True))
        self.assertTrue({"sop-created", "published"} <= actions)


class SignOffTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)
        self.ff = make_person("900002", "Fran", "Fire")
        self.other = make_person("900003", "Otto", "Other", station="02", shift="B")
        self.sop = published_sop(self.admin, requires_signoff=True, due_date=datetime.date(2026, 12, 5))

    def test_publish_assigns_every_active_member(self):
        self.assertEqual(SignOffAssignment.objects.filter(version=self.sop.published_version).count(), 3)

    def test_inactive_and_locked_people_are_not_assigned(self):
        make_person("900004", "Lee", "Left", status="separated")
        make_person("900005", "Lock", "Ed", sign_in_locked=True)
        sop = published_sop(self.admin, "Another", requires_signoff=True)
        ids = set(SignOffAssignment.objects.filter(version=sop.published_version).values_list("employee_id", flat=True))
        self.assertNotIn("900004", ids)
        self.assertNotIn("900005", ids)

    def test_audience_filter_by_station(self):
        sop = published_sop(self.admin, "Station only", requires_signoff=True, audience={"station": ["02"]})
        ids = set(SignOffAssignment.objects.filter(version=sop.published_version).values_list("employee_id", flat=True))
        self.assertEqual(ids, {"900003"})

    def test_sign_works_once(self):
        with hub_ok():
            so = services.sign(self.ff, self.sop.published_version)
            self.assertEqual(so.name, "Fran Fire")
            with self.assertRaises(RuleError):
                services.sign(self.ff, self.sop.published_version)
        self.assertEqual(SignOff.objects.count(), 1)

    def test_sign_fails_closed_when_hub_says_no(self):
        with hub_ok(False):
            with self.assertRaises(AccessDenied):
                services.sign(self.ff, self.sop.published_version)
        self.assertEqual(SignOff.objects.count(), 0)

    def test_cannot_sign_without_an_assignment(self):
        outsider = make_person("900009", "No", "Assignment")
        SignOffAssignment.objects.filter(employee_id="900009").delete()
        with hub_ok():
            with self.assertRaises(RuleError):
                services.sign(outsider, self.sop.published_version)

    def test_signoff_cannot_be_edited_or_deleted(self):
        with hub_ok():
            so = services.sign(self.ff, self.sop.published_version)
        so.name = "Changed"
        with self.assertRaises(ValidationError):
            so.save()
        with self.assertRaises(ValidationError):
            so.delete()

    def test_new_version_closes_old_assignments(self):
        revise_and_publish(self.admin, self.sop, "<h2>New</h2><p>Text</p>", requires_signoff=False)
        self.assertEqual(services.open_assignments(self.ff).count(), 0)

    def test_new_version_that_requires_signoff_asks_again(self):
        with hub_ok():
            services.sign(self.ff, self.sop.published_version)
        revise_and_publish(self.admin, self.sop, "<h2>New</h2><p>Text</p>", requires_signoff=True)
        self.assertEqual(services.open_assignments(self.ff).count(), 1)

    def test_cannot_sign_an_old_version(self):
        old = self.sop.published_version
        revise_and_publish(self.admin, self.sop, "<h2>New</h2><p>Text</p>", requires_signoff=True)
        with hub_ok():
            with self.assertRaises(RuleError):
                services.sign(self.ff, old)

    def test_open_assignments_hide_signed_items(self):
        with hub_ok():
            services.sign(self.ff, self.sop.published_version)
        self.assertEqual(services.open_assignments(self.ff).count(), 0)
        self.assertEqual(services.signed_list(self.ff).count(), 1)


class PackageTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)
        self.ff = make_person("900002", "Fran", "Fire")
        self.s1 = published_sop(self.admin, "One")
        self.s2 = published_sop(self.admin, "Two")
        self.package = Package.objects.create(name="Starting package")
        services.set_package_items(self.admin, self.package, [self.s1.pk, self.s2.pk])

    def test_package_needs_every_sop_opened(self):
        services.record_read(self.ff, self.s1.published_version)
        with hub_ok():
            with self.assertRaises(RuleError) as ctx:
                services.sign_package(self.ff, self.package)
        self.assertIn(self.s2.number, str(ctx.exception))

    def test_package_sign_creates_a_signoff_for_each_sop(self):
        for s in (self.s1, self.s2):
            services.record_read(self.ff, s.published_version)
        with hub_ok():
            services.sign_package(self.ff, self.package)
        self.assertEqual(SignOff.objects.filter(employee_id="900002").count(), 2)
        self.assertTrue(services.package_progress(self.ff, self.package)["all_signed"])
        with hub_ok():
            with self.assertRaises(RuleError):
                services.sign_package(self.ff, self.package)

    def test_package_sign_fails_closed(self):
        for s in (self.s1, self.s2):
            services.record_read(self.ff, s.published_version)
        with hub_ok(False):
            with self.assertRaises(AccessDenied):
                services.sign_package(self.ff, self.package)
        self.assertEqual(SignOff.objects.count(), 0)

    def test_read_marks_are_unique(self):
        services.record_read(self.ff, self.s1.published_version)
        services.record_read(self.ff, self.s1.published_version)
        self.assertEqual(ReadMark.objects.count(), 1)


class ReportTests(TestCase):
    def test_report_counts_and_groups(self):
        admin = make_person("900001", "Ada", "Admin", admin=True, station="01")
        a = make_person("900002", "A", "One", station="01")
        b = make_person("900003", "B", "Two", station="02")
        make_person("900004", "C", "Gone", station="02", status="separated")
        sop = published_sop(admin, requires_signoff=True, due_date=datetime.date(2026, 1, 1))
        with hub_ok():
            services.sign(a, sop.published_version)
        report = services.signoff_report(sop.published_version, "station", today=datetime.date(2026, 6, 1))
        self.assertEqual(report["total"], 3)       # admin, a, b (the separated person is left out)
        self.assertEqual(report["signed"], 1)
        self.assertEqual(report["not_yet"], 2)
        self.assertEqual(report["overdue"], 2)
        by = {r["group"]: r for r in report["rows"]}
        self.assertEqual(by["01"]["signed"], 1)
        self.assertEqual(by["02"]["not_yet"], 1)
        self.assertEqual(len(report["missing"]), 2)


class SmallHelperTests(TestCase):
    def test_synonyms_roundtrip(self):
        admin = make_person("900001", "Ada", "Admin", admin=True)
        services.save_synonyms(admin, "RIC = rapid intervention crew, rapid intervention\nbad line\n")
        from sop.models import Synonym
        self.assertEqual(Synonym.objects.get(term="ric").words(), ["rapid intervention crew", "rapid intervention"])
        services.save_synonyms(admin, "")
        self.assertEqual(Synonym.objects.count(), 0)

    def test_section_names(self):
        admin = make_person("900001", "Ada", "Admin", admin=True)
        section(4)
        services.update_section_names(admin, {4: "Fire Suppression"})
        self.assertEqual(section(4).label, "Fire Suppression")
