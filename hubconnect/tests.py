from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from hubconnect import hubclient
from hubconnect.auth import SESSION_KEY
from hubconnect.models import Person, Role
from hubconnect.roster import apply_roster, pull_roster
from sop.testutils import make_person


def member(eid, **kw):
    base = {"employee_id": eid, "first_name": "Test", "last_name": "Person", "work_email": "", "rank": "Firefighter",
            "station": "01", "unit": None, "shift": "A", "division": "Fire Suppression", "status": "active",
            "sign_in_locked": False, "may_use_app": True, "may_hold_elevated_role": False}
    base.update(kw)
    return base


class RosterTests(TestCase):
    def test_apply_adds_updates_and_removes(self):
        a, u, r = apply_roster([member("900001"), member("900002")])
        self.assertEqual((a, u, r), (2, 0, 0))
        a, u, r = apply_roster([member("900001", station="05")])
        self.assertEqual((a, u, r), (0, 1, 1))
        self.assertEqual(Person.objects.get(employee_id="900001").station, "05")
        self.assertFalse(Person.objects.get(employee_id="900002").may_use_app)   # missing from the feed
        self.assertTrue(Person.objects.filter(employee_id="900002").exists())    # never deleted

    def test_rows_without_employee_id_are_skipped(self):
        apply_roster([member(""), member(None)])
        self.assertEqual(Person.objects.count(), 0)

    def test_status_is_lowercased_and_lock_copied(self):
        apply_roster([member("900001", status="Separated", sign_in_locked=True)])
        p = Person.objects.get(employee_id="900001")
        self.assertEqual(p.status, "separated")
        self.assertFalse(p.is_active_member)

    def test_pull_roster_records_failure_without_crashing(self):
        with mock.patch("hubconnect.roster.fetch_roster", side_effect=hubclient.HubUnavailable("down")):
            sync = pull_roster()
        self.assertFalse(sync.ok)
        self.assertIn("down", sync.note)

    def test_pull_roster_success(self):
        with mock.patch("hubconnect.roster.fetch_roster", return_value=[member("900001")]):
            sync = pull_roster()
        self.assertTrue(sync.ok)
        self.assertEqual(sync.added, 1)


class CheckAccessTests(TestCase):
    @override_settings(HUB_URL="", HUB_API_TOKEN="", DEBUG=False)
    def test_not_configured_and_not_debug_fails_closed(self):
        make_person("900001")
        self.assertFalse(hubclient.check_access("900001")["allowed"])

    @override_settings(HUB_URL="", HUB_API_TOKEN="", DEBUG=True)
    def test_local_development_uses_local_people(self):
        make_person("900001")
        self.assertTrue(hubclient.check_access("900001")["allowed"])
        self.assertFalse(hubclient.check_access("999999")["allowed"])

    @override_settings(HUB_URL="https://hub.example", HUB_API_TOKEN="t", DEBUG=False)
    def test_unreachable_hub_fails_closed(self):
        with mock.patch("hubconnect.hubclient._get", side_effect=hubclient.HubUnavailable("down")):
            self.assertFalse(hubclient.check_access("900001")["allowed"])

    @override_settings(HUB_URL="https://hub.example", HUB_API_TOKEN="t", DEBUG=False)
    def test_hub_answers(self):
        with mock.patch("hubconnect.hubclient._get", return_value=(200, {"allowed": True, "sign_in_locked": False})):
            self.assertTrue(hubclient.check_access("900001")["allowed"])
        with mock.patch("hubconnect.hubclient._get", return_value=(200, {"allowed": True, "sign_in_locked": True})):
            self.assertFalse(hubclient.check_access("900001")["allowed"])
        with mock.patch("hubconnect.hubclient._get", return_value=(404, {"allowed": False})):
            self.assertFalse(hubclient.check_access("900001")["allowed"])
        with mock.patch("hubconnect.hubclient._get", return_value=(200, {})):
            self.assertFalse(hubclient.check_access("900001")["allowed"])

    @override_settings(HUB_URL="", HUB_API_TOKEN="")
    def test_fetch_roster_without_setup_raises(self):
        with self.assertRaises(hubclient.HubUnavailable):
            hubclient.fetch_roster()


class SignInTests(TestCase):
    @override_settings(DEBUG=True)
    def test_dev_sign_in_lists_only_active_people_and_signs_in(self):
        ok = make_person("900001", "Ok", "Person")
        make_person("900002", "Gone", "Person", status="separated")
        r = self.client.get(reverse("signin"))
        self.assertContains(r, "Ok Person")
        self.assertNotContains(r, "Gone Person")
        r = self.client.post(reverse("signin"), {"employee_id": "900001", "next": "/search/"})
        self.assertRedirects(r, "/search/", fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], "900001")

    @override_settings(DEBUG=True)
    def test_dev_sign_in_refuses_a_blocked_person(self):
        make_person("900002", "Gone", "Person", status="separated")
        self.client.post(reverse("signin"), {"employee_id": "900002"})
        self.assertNotIn(SESSION_KEY, self.client.session)

    @override_settings(DEBUG=False)
    def test_sign_in_page_is_closed_when_debug_is_off(self):
        make_person("900001")
        r = self.client.get(reverse("signin"))
        self.assertEqual(r.status_code, 503)
        r = self.client.post(reverse("signin"), {"employee_id": "900001"})
        self.assertEqual(r.status_code, 503)
        self.assertNotIn(SESSION_KEY, self.client.session)

    @override_settings(DEBUG=True)
    def test_open_redirect_is_blocked(self):
        make_person("900001")
        r = self.client.post(reverse("signin"), {"employee_id": "900001", "next": "https://evil.example/"})
        self.assertRedirects(r, "/", fetch_redirect_response=False)

    @override_settings(DEBUG=True)
    def test_sign_out(self):
        make_person("900001")
        self.client.post(reverse("signin"), {"employee_id": "900001"})
        self.client.post(reverse("signout"))
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_roster_refresh_is_administrator_only(self):
        reader = make_person("900001")
        session = self.client.session
        session[SESSION_KEY] = reader.employee_id
        session.save()
        self.assertEqual(self.client.post(reverse("roster_refresh")).status_code, 403)


class RoleTests(TestCase):
    def test_command_role_needs_both_rank_and_hub_flag(self):
        from hubconnect.auth import roles_for
        chief = make_person("900001", rank="Fire Chief", may_hold_elevated_role=True)
        self.assertIn(Role.COMMAND, roles_for(chief))
        no_flag = make_person("900002", rank="Fire Chief", may_hold_elevated_role=False)
        self.assertNotIn(Role.COMMAND, roles_for(no_flag))
        captain = make_person("900003", rank="Fire Captain", may_hold_elevated_role=True)
        self.assertNotIn(Role.COMMAND, roles_for(captain))

    def test_administrator_is_only_by_role_row(self):
        from hubconnect.auth import roles_for
        chief = make_person("900001", rank="Fire Chief", may_hold_elevated_role=True)
        self.assertNotIn(Role.ADMINISTRATOR, roles_for(chief))
        make_person("900002", admin=True)
        self.assertIn(Role.ADMINISTRATOR, roles_for(Person.objects.get(employee_id="900002")))


class CommandTests(TestCase):
    def test_make_admin(self):
        from django.core.management import call_command
        make_person("900001")
        call_command("make_admin", "900001")
        self.assertTrue(Role.objects.filter(employee_id="900001", role=Role.ADMINISTRATOR).exists())
        call_command("make_admin", "900001", "--remove")
        self.assertFalse(Role.objects.filter(employee_id="900001").exists())

    def test_seed_demo_refuses_outside_debug(self):
        from django.core.management import CommandError, call_command
        with override_settings(DEBUG=False):
            with self.assertRaises(CommandError):
                call_command("seed_demo")
