import tempfile
from pathlib import Path

from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.management import call_command
from django.http import HttpResponse
from django.test import SimpleTestCase, RequestFactory, override_settings

from core.middleware import HtmlRevalidationMiddleware


class AssetCacheTests(SimpleTestCase):
    def test_html_revalidates_without_weakening_private_policy(self):
        response = HttpResponse("page", headers={"Cache-Control": "private, no-store"})
        result = HtmlRevalidationMiddleware(lambda request: response)(RequestFactory().get("/"))
        for value in ("no-store", "private", "no-cache", "must-revalidate", "max-age=0"):
            self.assertIn(value, result["Cache-Control"])
        asset = HttpResponse("css", content_type="text/css", headers={"Cache-Control": "public, max-age=600"})
        self.assertEqual(HtmlRevalidationMiddleware(lambda request: asset)(None)["Cache-Control"], "public, max-age=600")

    def test_manifest_changes_url_when_content_changes_with_same_mtime(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / "source"
            source.mkdir()
            css = source / "test.css"
            css.write_text("body{color:red}")
            options = dict(DEBUG=False, STATIC_ROOT=Path(root) / "collected", STATICFILES_DIRS=[source],
                           STATICFILES_FINDERS=["django.contrib.staticfiles.finders.FileSystemFinder"],
                           STORAGES={"staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}})
            with override_settings(**options):
                call_command("collectstatic", interactive=False, verbosity=0)
            with override_settings(**options):
                old_url = staticfiles_storage.url("test.css")
                self.assertNotEqual(old_url, "/static/test.css")
            stamp = css.stat().st_mtime
            css.write_text("body{color:tan}")
            import os
            os.utime(css, (stamp, stamp))
            # A normal collectstatic still hashes changed source content.
            with override_settings(**options):
                call_command("collectstatic", interactive=False, verbosity=0)
            with override_settings(**options):
                new_url = staticfiles_storage.url("test.css")
                self.assertNotEqual(old_url, new_url)
                self.assertTrue((Path(options["STATIC_ROOT"]) / new_url.removeprefix("/static/")).exists())
