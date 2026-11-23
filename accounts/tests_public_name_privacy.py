import json
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Role
from .public_members import build_public_members_payload


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PublicNamePrivacyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("privacy-member", email="member@example.test")
        self.profile = self.user.profile
        self.profile.first_name = "GeheimerVorname"
        self.profile.last_name = "GeheimerNachname"
        self.profile.vulgo = "Newton"
        self.profile.save()
        self.profile.roles.add(Role.objects.get(code="BURSCH"), Role.objects.get(code="SENIOR"))

    def hide(self):
        self.profile.hide_real_name_on_website = True
        self.profile.save()

    def test_default_preserves_current_snapshot(self):
        member = build_public_members_payload()["sections"]["salon"]["members"][0]
        self.assertFalse(self.profile.hide_real_name_on_website)
        self.assertEqual(member["display_name"], "GeheimerVorname GeheimerNachname")

    def test_snapshot_removes_all_name_fields_in_every_section(self):
        before = build_public_members_payload()["content_hash"]
        self.hide()
        response = self.client.get(reverse("api-v1-public-members"))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertNotEqual(before, payload["content_hash"])
        self.assertNotIn("GeheimerVorname", json.dumps(payload))
        self.assertNotIn("GeheimerNachname", json.dumps(payload))
        for section in ("salon", "committee"):
            member = payload["sections"][section]["members"][0]
            self.assertEqual((member["first_name"], member["last_name"]), ("", ""))
            self.assertEqual((member["name"], member["display_name"], member["vulgo"]), ("Newton",) * 3)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.full_name, "GeheimerVorname GeheimerNachname")
        self.profile.hide_real_name_on_website = False
        self.profile.save()
        self.assertEqual(before, build_public_members_payload()["content_hash"])

    def test_no_vulgo_has_neutral_fallback(self):
        self.profile.vulgo = ""
        self.hide()
        member = build_public_members_payload()["sections"]["salon"]["members"][0]
        self.assertEqual(member["display_name"], "Mitglied")

    def test_member_can_toggle_own_checkbox(self):
        self.client.force_login(self.user)
        url = reverse("profile-edit", args=[self.profile.pk])
        page = self.client.get(url)
        self.assertContains(page, "Klarnamen auf Webseite verbergen")
        self.assertContains(page, "Vorname")
        self.assertContains(page, "Nachname")
        self.assertNotContains(page, "First name")
        self.assertNotContains(page, "Last name")
        data = {"first_name": self.profile.first_name, "last_name": self.profile.last_name,
                "email": self.user.email, "vulgo": self.profile.vulgo}
        for extra, expected in (({"hide_real_name_on_website": "on"}, True), ({}, False)):
            self.assertEqual(self.client.post(url, {**data, **extra}).status_code, 302)
            self.profile.refresh_from_db()
            self.assertEqual(self.profile.hide_real_name_on_website, expected)

    def test_other_member_cannot_change_preference(self):
        other = User.objects.create_user("other-member")
        self.client.force_login(other)
        response = self.client.post(reverse("profile-edit", args=[self.profile.pk]), {"hide_real_name_on_website": "on"})
        self.assertRedirects(response, reverse("profile-detail", args=[other.profile.pk]), fetch_redirect_response=False)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.hide_real_name_on_website)

    def test_admin_can_change_preference(self):
        admin = User.objects.create_user("privacy-admin")
        admin.profile.roles.add(Role.objects.get(code="ADMIN"))
        self.client.force_login(admin)
        response = self.client.post(reverse("profile-edit", args=[self.profile.pk]), {
            "first_name": self.profile.first_name, "last_name": self.profile.last_name,
            "email": self.user.email, "vulgo": self.profile.vulgo, "hide_real_name_on_website": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.hide_real_name_on_website)

    @override_settings(PUBLIC_MEDIA_BASE_URL="https://intern.example.test/media/")
    def test_snapshot_photo_url_does_not_leak_upload_name(self):
        with tempfile.TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            image = BytesIO()
            Image.new("RGB", (160, 160), "green").save(image, "JPEG")
            self.profile.photo = SimpleUploadedFile("GeheimerVorname-GeheimerNachname.jpg", image.getvalue(), content_type="image/jpeg")
            self.hide()
            payload = build_public_members_payload()
            raw = json.dumps(payload).lower()
            self.assertNotIn("geheimervorname", raw)
            self.assertNotIn("geheimernachname", raw)
            photo = payload["sections"]["salon"]["members"][0]["photo"]
            self.assertIn("member-photo-", photo["variants"]["small"]["url"])

    @override_settings(PUBLIC_MEDIA_BASE_URL="https://intern.example.test/media/")
    def test_enabling_hides_previously_published_named_derivatives(self):
        with tempfile.TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            image = BytesIO()
            Image.new("RGB", (160, 160), "green").save(image, "JPEG")
            self.profile.photo = SimpleUploadedFile("GeheimerVorname.jpg", image.getvalue(), content_type="image/jpeg")
            self.profile.save()
            build_public_members_payload()
            public_root = Path(directory) / "public" / "members" / str(self.profile.pk)
            self.assertTrue(any(p.name.startswith("geheimervorname") for p in public_root.iterdir()))
            with self.captureOnCommitCallbacks(execute=True):
                self.hide()
            build_public_members_payload()
            names = [p.name for p in public_root.iterdir()]
            self.assertTrue(names)
            self.assertTrue(all(name.startswith("member-photo-") for name in names))
