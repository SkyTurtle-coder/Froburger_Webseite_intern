from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import MemorialEntry


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class MemorialSearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("memorial-reader")
        cls.older = MemorialEntry.objects.create(display_name="Hans Muster v/o Atlas", death_date=date(2020, 1, 1), is_published=True)
        cls.newer = MemorialEntry.objects.create(display_name="Peter Muster v/o Orion", death_date=date(2024, 1, 1), is_published=True)
        cls.hidden = MemorialEntry.objects.create(display_name="Hans Geheim v/o Atlas", is_published=False)
        cls.linked = MemorialEntry.objects.create(display_name="Historischer Eintrag", member_profile=cls.user.profile, is_published=True)
        cls.user.profile.vulgo = "Cerevis"
        cls.user.profile.save()

    def setUp(self):
        self.client.force_login(self.user)
        self.url = reverse("memorial-page")

    def test_search_by_name_or_vulgo_and_multiple_terms(self):
        for query, expected in [("atlas", [self.older]), ("  MUSTER  Hans ", [self.older]), ("Cerevis", [self.linked]), ("Muster", [self.newer, self.older])]:
            with self.subTest(query=query):
                response = self.client.get(self.url, {"q": query})
                self.assertEqual(list(response.context["memorial_entries"]), expected)
                self.assertEqual(response.context["memorial_count"], len(expected))
                self.assertEqual(response.context["memorial_total"], 3)
                self.assertNotContains(response, "Hans Geheim")
                self.assertNotContains(response, reverse("memorial-create"))
                self.assertNotContains(response, reverse("memorial-edit", args=[self.older.pk]))

    def test_empty_search_shows_all_published_entries(self):
        response = self.client.get(self.url, {"q": "  "})
        self.assertEqual(response.context["memorial_count"], 3)
        self.assertNotContains(response, "Hans Geheim")
        self.assertNotContains(response, "Zurücksetzen")

    def test_no_match_has_clear_message_and_reset(self):
        response = self.client.get(self.url, {"q": "Niemand"})
        self.assertContains(response, "Keine Einträge für „Niemand“ gefunden.")
        self.assertContains(response, "0 von 3 Einträgen gefunden")
        self.assertContains(response, "Zurücksetzen")

    def test_query_is_escaped(self):
        response = self.client.get(self.url, {"q": '<script>alert(1)</script>'})
        self.assertNotContains(response, '<script>alert(1)</script>')
        self.assertContains(response, '&lt;script&gt;')

    def test_anonymous_search_requires_login(self):
        self.client.logout()
        response = self.client.get(self.url, {"q": "Muster"})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)
