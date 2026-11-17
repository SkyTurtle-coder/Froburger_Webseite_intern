from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase

from accounts.models import Profile, Role


class TestAccountCleanupTests(TestCase):
    def setUp(self):
        self.source = (Path(__file__).resolve().parents[1] / "deploy/remove-test-accounts.py").read_text()
        User = get_user_model()
        self.target = User.objects.create(username="cleanup-target")
        Profile.objects.filter(user=self.target).update(first_name="AV", last_name="Admin", vulgo="")
        self.assertEqual(self.target.profile.pk, 1)
        self.real = User.objects.create(username="real-admin", is_active=True)
        self.real.profile.roles.add(Role.objects.get(code="ADMIN"))

    def test_removes_target_user_and_profile_only(self):
        exec(self.source, {})
        self.assertFalse(get_user_model().objects.filter(pk=self.target.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.real.pk).exists())

    def test_refuses_changed_identity(self):
        Profile.objects.filter(user=self.target).update(first_name="Real member")
        with self.assertRaisesRegex(RuntimeError, "Name oder Vulgo"):
            exec(self.source, {})
        self.assertTrue(get_user_model().objects.filter(pk=self.target.pk).exists())

    def test_preserves_last_admin(self):
        self.real.profile.roles.clear()
        with self.assertRaisesRegex(RuntimeError, "anderer aktiver"):
            exec(self.source, {})
        self.assertTrue(get_user_model().objects.filter(pk=self.target.pk).exists())

    def test_protected_content_aborts_without_deleting_user(self):
        from forum.models import Issue
        Issue.objects.create(author=self.target, title="Keep this", description="Shared content")
        with self.assertRaisesRegex(RuntimeError, "Geschuetzte"):
            exec(self.source, {})
        self.assertTrue(get_user_model().objects.filter(pk=self.target.pk).exists())
        self.assertEqual(Issue.objects.count(), 1)
