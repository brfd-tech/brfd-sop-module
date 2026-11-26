from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from hubconnect import oidc
from hubconnect.auth import SESSION_KEY
from sop.testutils import make_person

CONFIGURED = dict(HUB_URL="https://hub.example", HUB_CLIENT_ID="cid", HUB_CLIENT_SECRET="secret",
                  HUB_API_TOKEN="t", DEBUG=False)


class FakeClient:
    def __init__(self, token=None, error=None):
        self.token, self.error = token, error

    def authorize_redirect(self, request, uri):
        from django.http import HttpResponseRedirect
        self.uri = uri
        return HttpResponseRedirect("https://hub.example/o/authorize/?x=1")

    def authorize_access_token(self, request):
        if self.error:
            raise self.error
        return self.token


@override_settings(**CONFIGURED)
class HubSignInTests(TestCase):
    def test_available_needs_all_three_settings(self):
        self.assertTrue(oidc.available())
        with override_settings(HUB_CLIENT_SECRET=""):
            self.assertFalse(oidc.available())

    def test_signin_redirects_to_hub_and_remembers_next(self):
        fake = FakeClient()
        with mock.patch("hubconnect.oidc._client", return_value=fake):
            r = self.client.get(reverse("signin") + "?next=/search/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("https://hub.example/o/authorize/"))
        self.assertTrue(fake.uri.endswith("/signin/callback/"))
        self.assertEqual(self.client.session[oidc.NEXT_KEY], "/search/")

    def test_unreachable_hub_at_start_shows_error_page(self):
        broken = mock.Mock()
        broken.authorize_redirect.side_effect = RuntimeError("down")
        with mock.patch("hubconnect.oidc._client", return_value=broken):
            r = self.client.get(reverse("signin"))
        self.assertEqual(r.status_code, 503)
        self.assertContains(r, "could not be reached", status_code=503)

    def _callback(self, token=None, error=None, query=""):
        session = self.client.session
        session[oidc.NEXT_KEY] = "/search/"
        session.save()
        with mock.patch("hubconnect.oidc._client", return_value=FakeClient(token, error)):
            return self.client.get(reverse("signin_callback") + query)

    def test_good_callback_signs_in_and_goes_to_next(self):
        make_person("900001")
        with mock.patch("hubconnect.views.check_access", return_value={"allowed": True}):
            r = self._callback({"userinfo": {"sub": "900001"}})
        self.assertRedirects(r, "/search/", fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], "900001")

    def test_hub_says_no_fails_closed(self):
        make_person("900001")
        with mock.patch("hubconnect.views.check_access", return_value={"allowed": False}):
            r = self._callback({"userinfo": {"sub": "900001"}})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_person_not_in_roster_copy_is_refused(self):
        r = self._callback({"userinfo": {"sub": "900777"}})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_inactive_person_is_refused(self):
        make_person("900002", status="separated")
        r = self._callback({"userinfo": {"sub": "900002"}})
        self.assertEqual(r.status_code, 403)

    def test_failed_code_exchange_is_refused(self):
        make_person("900001")
        r = self._callback(error=RuntimeError("bad state"))
        self.assertEqual(r.status_code, 400)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_token_without_sub_is_refused(self):
        r = self._callback({"userinfo": {}})
        self.assertEqual(r.status_code, 403)

    def test_hub_error_parameter_is_refused(self):
        r = self._callback(query="?error=access_denied")
        self.assertEqual(r.status_code, 403)

    def test_next_outside_site_is_ignored(self):
        make_person("900001")
        session = self.client.session
        session[oidc.NEXT_KEY] = "https://evil.example/"
        session.save()
        with mock.patch("hubconnect.oidc._client", return_value=FakeClient({"userinfo": {"sub": "900001"}})), \
                mock.patch("hubconnect.views.check_access", return_value={"allowed": True}):
            r = self.client.get(reverse("signin_callback"))
        self.assertRedirects(r, "/", fetch_redirect_response=False)

    @override_settings(HUB_CLIENT_ID="")
    def test_callback_closed_when_not_configured(self):
        self.assertEqual(self.client.get(reverse("signin_callback")).status_code, 503)

    def test_dev_picker_is_not_used_when_hub_is_configured(self):
        make_person("900001")
        with mock.patch("hubconnect.oidc._client", return_value=FakeClient()):
            r = self.client.post(reverse("signin"), {"employee_id": "900001"})
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertNotEqual(r.status_code, 200)
