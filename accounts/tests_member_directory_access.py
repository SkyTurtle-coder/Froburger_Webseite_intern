"""Member profile read access must never imply profile administration rights."""
import tempfile
from datetime import date
from io import BytesIO

from PIL import Image
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Profile, Role


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class MemberDirectoryAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.viewer = User.objects.create_user("directory-viewer", email="viewer@example.com")
        cls.target = User.objects.create_user("directory-target", email="target@example.com", password="original-password")
        cls.target.profile.first_name = "Anna"
        cls.target.profile.last_name = "Muster"
        cls.target.profile.birth_date = date(1990, 4, 12)
        cls.target.profile.save()
        cls.admin = User.objects.create_user("directory-admin", email="admin@example.com")
        cls.admin.profile.roles.add(Role.objects.get(code="ADMIN"))

    def setUp(self):
        self.client.force_login(self.viewer)
        self.detail_url = reverse("profile-detail", args=[self.target.profile.pk])
        self.edit_url = reverse("profile-edit", args=[self.target.profile.pk])
        self.photo_url = reverse("profile-photo", args=[self.target.profile.pk])
        self.reset_url = reverse("profile-password-reset", args=[self.target.profile.pk])

    def save_photo(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=directory))
        image = BytesIO()
        Image.new("RGB", (16, 16), "green").save(image, format="PNG")
        self.target.profile.photo = SimpleUploadedFile("portrait.png", image.getvalue(), content_type="image/png")
        self.target.profile.save()

    def test_directory_links_other_members_and_displays_their_photo(self):
        self.save_photo()
        response = self.client.get(reverse("member-directory"))
        self.assertContains(response, f'href="{self.detail_url}"')
        self.assertContains(response, "Anna Muster")
        self.assertContains(response, f'src="{self.photo_url}"')
        self.assertNotContains(response, reverse("user-create"))

    def test_directory_preserves_standard_icons_and_initials_fallback(self):
        response = self.client.get(reverse("member-directory"))
        self.assertContains(response, '<div class="avatar-card__placeholder">AM</div>', html=True)
        self.target.profile.avatar_icon = "fux_m"
        self.target.profile.save()
        response = self.client.get(reverse("member-directory"))
        self.assertContains(response, "images/profile-icons/Fux_M-384.png")

    def test_member_can_read_birthday_but_sees_no_write_controls_or_birth_year(self):
        response = self.client.get(self.detail_url)
        self.assertContains(response, "Anna")
        self.assertNotContains(response, f'href="{self.edit_url}"')
        self.assertNotContains(response, self.reset_url)
        self.assertNotContains(response, "Geburtsdatum")
        self.assertNotContains(response, "12.04.1990")
        self.assertContains(response, "<dd>12. April</dd>", html=True)

    def test_own_profile_and_admin_keep_full_birth_date(self):
        for viewer in (self.target, self.admin):
            with self.subTest(viewer=viewer):
                self.client.force_login(viewer)
                self.assertContains(self.client.get(self.detail_url), "<dd>12.04.1990</dd>", html=True)

    def test_member_can_read_other_photo(self):
        self.save_photo()
        response = self.client.get(self.photo_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertTrue(b"".join(response.streaming_content).startswith(b"\x89PNG"))
        response.close()

    def test_anonymous_cannot_read_or_write_profiles(self):
        self.client.logout()
        for url in (reverse("member-directory"), self.detail_url, self.edit_url, reverse("user-create"), self.reset_url):
            for method in (self.client.get, self.client.post):
                with self.subTest(url=url, method=method.__name__):
                    response = method(url)
                    self.assertEqual(response.status_code, 302)
                    self.assertIn(reverse("login"), response.url)
        self.assertEqual(self.client.get(self.photo_url).status_code, 404)

    def test_every_non_admin_role_is_read_only_for_other_members(self):
        # Includes WEB_X, officers and users without any role, even when they
        # forge POSTs directly instead of using the visible navigation.
        original_user_count = User.objects.count()
        original_profile_count = Profile.objects.count()
        for role in [None, *Role.objects.exclude(code="ADMIN")]:
            self.viewer.profile.roles.set([] if role is None else [role])
            with self.subTest(role=role):
                self.assertEqual(self.client.get(self.detail_url).status_code, 200)
                self.assertEqual(self.client.get(self.edit_url).status_code, 302)
                response = self.client.post(self.edit_url, {
                    "first_name": "Overwritten", "last_name": "Account", "email": "takeover@example.com",
                    "roles": [Role.objects.get(code="ADMIN").pk], "user": self.viewer.pk,
                })
                self.assertEqual(response.status_code, 302)
                for url in (reverse("user-create"), reverse("member-import"), self.reset_url):
                    self.assertEqual(self.client.get(url).status_code, 403)
                    response = self.client.post(url, {
                        "email": "new@example.com", "first_name": "New", "last_name": "Member",
                        "new_password1": "compromised-password", "new_password2": "compromised-password",
                    })
                    self.assertEqual(response.status_code, 403)
                self.target.refresh_from_db()
                self.target.profile.refresh_from_db()
                self.assertEqual(self.target.email, "target@example.com")
                self.assertEqual(self.target.profile.first_name, "Anna")
                self.assertTrue(self.target.check_password("original-password"))
                self.assertFalse(self.target.profile.has_role("ADMIN"))
                self.assertEqual(User.objects.count(), original_user_count)
                self.assertEqual(Profile.objects.count(), original_profile_count)

    def test_own_profile_edit_cannot_elevate_roles_or_reassign_user(self):
        response = self.client.post(reverse("profile-edit", args=[self.viewer.profile.pk]), {
            "first_name": "Updated", "last_name": "Self", "email": "viewer@example.com",
            "roles": [Role.objects.get(code="ADMIN").pk], "user": self.target.pk,
            "is_staff": "true", "is_superuser": "true",
        })
        self.assertEqual(response.status_code, 302)
        self.viewer.refresh_from_db()
        self.viewer.profile.refresh_from_db()
        self.assertEqual(self.viewer.profile.first_name, "Updated")
        self.assertEqual(self.viewer.profile.user_id, self.viewer.pk)
        self.assertFalse(self.viewer.profile.has_role("ADMIN"))
        self.assertFalse(self.viewer.is_staff)
        self.assertFalse(self.viewer.is_superuser)

    def test_admin_can_still_edit_and_create_members(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.detail_url)
        self.assertContains(response, f'href="{self.edit_url}"')
        self.assertContains(response, self.reset_url)
        self.assertEqual(self.client.get(self.edit_url).status_code, 200)
        self.assertEqual(self.client.get(reverse("user-create")).status_code, 200)
        response = self.client.post(self.edit_url, {
            "first_name": "Edited", "last_name": "Muster", "email": "target@example.com",
        })
        self.assertEqual(response.status_code, 302)
        self.target.profile.refresh_from_db()
        self.assertEqual(self.target.profile.first_name, "Edited")
        response = self.client.post(reverse("user-create"), {
            "email": "new@example.com", "first_name": "New", "last_name": "Member",
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(email="new@example.com").exists())
