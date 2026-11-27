"""Phase 0 checks: the project starts, the health check answers, and nothing sensitive is exposed."""
from django.apps import apps
from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, TestCase


class SkeletonTests(TestCase):
    def test_health_check_answers_ok(self):
        r = self.client.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, b"ok")

    def test_logo_fonts_and_stylesheet_are_in_the_project(self):
        """Static files are served from the collected folder on the server, so check the sources exist."""
        for path in ("sop/sop.css", "sop/brand/BRFD_Dark_Compact.svg", "sop/brand/BRFD_Light_Compact.svg",
                     "sop/brand/BRFD_Dark_Full.svg", "sop/brand/BRFD_Light_Full.svg",
                     "sop/fonts/montserrat-latin-wght-normal.woff2", "sop/fonts/roboto-latin-wght-normal.woff2"):
            self.assertIsNotNone(finders.find(path), path)


class SettingsTests(SimpleTestCase):
    def test_django_admin_is_not_installed(self):
        self.assertFalse(apps.is_installed("django.contrib.admin"))

    def test_both_module_apps_are_installed(self):
        self.assertTrue(apps.is_installed("hubconnect"))
        self.assertTrue(apps.is_installed("sop"))

    def test_settings_file_holds_no_secret_values(self):
        source = (settings.BASE_DIR / "config" / "settings.py").read_text()
        # Each secret is read from the environment, never written as a value in this file.
        for name in ("HUB_API_TOKEN", "HUB_CLIENT_ID", "HUB_CLIENT_SECRET"):
            self.assertIn(f'{name} = os.environ.get("{name}", "")', source)
