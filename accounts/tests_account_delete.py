from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from documents.models import Document, SpreadsheetRevision
from events.models import Event, EventSignup
from forum.models import Comment, Issue

from .models import Profile, Role


class ProfileAccountDeleteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("portal-admin")
        cls.admin.profile.roles.add(Role.objects.get(code="ADMIN"))
        cls.member = User.objects.create_user("member")
        cls.target = User.objects.create_user("delete-target")
        cls.profile_pk = cls.target.profile.pk
        cls.profile_url = reverse("profile-detail", args=[cls.profile_pk])
        cls.delete_url = reverse("profile-account-delete", args=[cls.profile_pk])

    def test_requires_admin_role_and_protects_own_account(self):
        self.assertEqual(self.client.get(self.delete_url).status_code, 302)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(self.profile_url), self.delete_url)
        self.assertEqual(self.client.get(self.delete_url).status_code, 403)
        self.assertEqual(self.client.post(self.delete_url, {"confirm": "yes"}).status_code, 403)

        self.client.force_login(self.admin)
        own_url = reverse("profile-account-delete", args=[self.admin.profile.pk])
        self.assertEqual(self.client.get(own_url).status_code, 403)
        self.assertEqual(self.client.post(own_url, {"confirm": "yes"}).status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.target.pk).exists())

    def test_requires_confirmation_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertContains(client.get(self.profile_url), self.delete_url)
        page = client.get(self.delete_url)
        self.assertContains(page, self.target.username)
        self.assertContains(page, self.profile_url)
        self.assertEqual(client.post(self.delete_url, {"confirm": "yes"}).status_code, 403)
        self.assertEqual(client.post(self.delete_url, {}, HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value).status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.target.pk).exists())

    def test_deletes_account_and_photos_but_preserves_linked_content(self):
        self.client.force_login(self.admin)
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(MEDIA_ROOT=directory))
        photo = directory / "avatars/target.png"
        photo.parent.mkdir()
        photo.write_bytes(b"test")
        public_photo = directory / "public" / "members" / str(self.profile_pk) / "thumbnail.png"
        public_photo.parent.mkdir(parents=True)
        public_photo.write_bytes(b"test")
        Profile.objects.filter(pk=self.profile_pk).update(photo="avatars/target.png")

        document = Document.objects.create(title="Document", uploaded_by=self.target)
        revision = SpreadsheetRevision.objects.create(document=document, revision=1, saved_by=self.target)
        issue = Issue.objects.create(title="Issue", author=self.target)
        comment = Comment.objects.create(issue=issue, author=self.target, body="Comment")
        now = timezone.now()
        event = Event.objects.create(title="Event", start=now, end=now + timedelta(hours=1))
        signup = EventSignup.objects.create(
            event=event, member_profile=self.target.profile, vulgo="Member", attending=True, deleted_at=now,
        )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.delete_url, {"confirm": "yes"})
        self.assertRedirects(response, reverse("profile-list"))
        self.assertFalse(User.objects.filter(pk=self.target.pk).exists())
        self.assertFalse(Profile.objects.filter(pk=self.profile_pk).exists())
        self.assertFalse(photo.exists())
        self.assertFalse(public_photo.exists())
        self.assertEqual(self.client.post(self.delete_url, {"confirm": "yes"}).status_code, 404)
        for instance, field in (
            (document, "uploaded_by_id"),
            (revision, "saved_by_id"),
            (issue, "author_id"),
            (comment, "author_id"),
            (signup, "member_profile_id"),
        ):
            instance.refresh_from_db()
            self.assertIsNone(getattr(instance, field))
        self.assertContains(self.client.get(issue.get_absolute_url()), "Gel\u00f6schtes Konto")
