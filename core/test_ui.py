from datetime import date, datetime, timezone as datetime_timezone
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import Role
from core.views import dashboard_birthdays


class NavigationAndUiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_role = Role.objects.get(code="ADMIN")
        cls.webx_role = Role.objects.get(code="WEB_X")

        cls.member = User.objects.create_user(username="member-ui", password="testpass123")
        cls.member.profile.first_name = "Philipp"
        cls.member.profile.last_name = "Thuerlemann"
        cls.member.profile.vulgo = "Newton"
        cls.member.profile.save()

        cls.admin = User.objects.create_user(username="admin-ui", password="testpass123")
        cls.admin.profile.first_name = "Ada"
        cls.admin.profile.last_name = "Admin"
        cls.admin.profile.roles.add(cls.admin_role)
        cls.admin.profile.save()

        cls.webx = User.objects.create_user(username="webx-ui", password="testpass123")
        cls.webx.profile.first_name = "Wera"
        cls.webx.profile.last_name = "Web"
        cls.webx.profile.roles.add(cls.webx_role)
        cls.webx.profile.save()

        cls.profile_a = User.objects.create_user(username="alpha", password="testpass123")
        cls.profile_a.profile.first_name = "Anna"
        cls.profile_a.profile.last_name = "Aebi"
        cls.profile_a.profile.vulgo = "Zeta"
        cls.profile_a.profile.save()

        cls.profile_b = User.objects.create_user(username="beta", password="testpass123")
        cls.profile_b.profile.first_name = "Berta"
        cls.profile_b.profile.last_name = "Mueller"
        cls.profile_b.profile.vulgo = "Alpha"
        cls.profile_b.profile.save()

        cls.profile_c = User.objects.create_user(username="gamma", password="testpass123")
        cls.profile_c.profile.first_name = "Clara"
        cls.profile_c.profile.last_name = "Oeri"
        cls.profile_c.profile.vulgo = ""
        cls.profile_c.profile.save()

    def setUp(self):
        cache.clear()

    @patch("core.views.timezone.now", return_value=datetime(2026, 12, 31, 22, 45, tzinfo=datetime_timezone.utc))
    def test_dashboard_birthdays_are_visible_to_other_members_and_ordered_across_new_year(self, _clock):
        self.profile_a.profile.birth_date = date(1980, 12, 31)
        self.profile_a.profile.save(update_fields=["birth_date"])
        self.profile_b.profile.birth_date = date(1985, 1, 2)
        self.profile_b.profile.save(update_fields=["birth_date"])
        self.profile_c.profile.birth_date = date(1970, 1, 1)
        self.profile_c.profile.save(update_fields=["birth_date"])
        for viewer in (self.member, self.webx):
            with self.subTest(viewer=viewer):
                self.client.force_login(viewer)
                response = self.client.get(reverse("dashboard"))
                self.assertContains(response, "Alles Gute zum Geburtstag!")
                self.assertContains(response, "data-birthday-confetti")
                html = response.content.decode()
                self.assertLess(html.index('class="hero-card"'), html.index('id="dashboard-birthdays-title"'))
                self.assertLess(html.index('id="dashboard-birthdays-title"'), html.index("Kommende Anlässe"))
                self.assertEqual([entry[1] for entry in response.context["birthdays_today"]], ["Zeta"])
                self.assertEqual([entry[0] for entry in response.context["upcoming_birthdays"]],
                                 [date(2027, 1, 1), date(2027, 1, 2)])
                self.assertNotContains(response, "31.12.1980")

    def test_dashboard_uses_local_calendar_day_and_shows_no_confetti_when_no_one_celebrates(self):
        self.profile_a.profile.birth_date = date(1980, 12, 31)
        self.profile_a.profile.save(update_fields=["birth_date"])
        with patch("core.views.timezone.now", return_value=datetime(2026, 12, 31, 23, 45, tzinfo=datetime_timezone.utc)):
            self.client.force_login(self.member)
            response = self.client.get(reverse("dashboard"))
        self.assertContains(response, 'data-birthday-date="2027-01-01"')
        self.assertNotContains(response, "data-birthday-confetti")
        html = response.content.decode()
        self.assertLess(html.index("Kommende Anlässe"), html.index('id="dashboard-birthdays-title"'))

    def test_dashboard_birthdays_skip_inactive_and_deceased_members_and_handle_leap_day(self):
        self.profile_a.profile.birth_date = date(1980, 2, 29)
        self.profile_a.profile.save(update_fields=["birth_date"])
        self.profile_b.profile.birth_date = date(1985, 2, 28)
        self.profile_b.profile.death_date = date(2026, 1, 1)
        self.profile_b.profile.save(update_fields=["birth_date", "death_date"])
        self.profile_c.is_active = False
        self.profile_c.save(update_fields=["is_active"])
        self.profile_c.profile.birth_date = date(1980, 2, 28)
        self.profile_c.profile.save(update_fields=["birth_date"])

        self.assertEqual(dashboard_birthdays(date(2027, 2, 28)),
                         ([(date(2027, 2, 28), "Zeta", self.profile_a.profile.pk)], []))
        self.assertEqual(dashboard_birthdays(date(2028, 2, 28)),
                         ([], [(date(2028, 2, 29), "Zeta", self.profile_a.profile.pk)]))

    def test_activation_video_is_at_end_of_first_help_section(self):
        response = self.client.get(reverse("login_help"))
        html = response.content.decode()
        start = html.index('id="erste-anmeldung"')
        end = html.index('id="anmelden"')
        section = html[start:end]
        self.assertIn('public/help-videos/activation-5a707b24e20d-hls-v1/fallback.mp4', section)
        self.assertIn('controls playsinline preload="none"', section)
        self.assertNotIn('autoplay', section)
        self.assertGreater(section.index('<video'), section.index('help-rules'))

    def test_public_help_lists_multiple_admins_without_email_or_private_links(self):
        self.admin.email = "private-admin@example.com"
        self.admin.save()
        self.admin.profile.vulgo = "Atlas"
        self.admin.profile.save()
        self.profile_a.profile.roles.add(self.admin_role)
        response = self.client.get(reverse("login_help"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Administrator(en)")
        self.assertContains(response, "Ada Admin")
        self.assertContains(response, "v/o Atlas")
        self.assertContains(response, "Anna Aebi")
        self.assertContains(response, "v/o Zeta")
        self.assertNotContains(response, self.admin.email)
        self.assertNotContains(response, "mailto:")
        self.assertNotContains(response, "Wera Web")
        self.assertNotContains(response, reverse("profile-detail", args=[self.admin.profile.pk]))
        self.assertEqual(set(response.context["administrators"][0]), {"first_name", "last_name", "vulgo", "photo_url"})

    def test_help_admin_portrait_is_public_without_storage_path(self):
        from io import BytesIO
        self.admin.profile.photo = "avatars/private-admin-email@example.com.png"
        self.admin.profile.save()
        url = reverse("help-admin-photo", args=[self.admin.profile.pk])
        page = self.client.get(reverse("login_help"))
        self.assertContains(page, url)
        self.assertNotContains(page, "avatars/private-admin-email")
        with patch("django.db.models.fields.files.FieldFile.open", return_value=BytesIO(b"portrait")):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(b"".join(response.streaming_content), b"portrait")
            self.assertIn("no-store", response["Cache-Control"])
            self.assertNotIn("private-admin-email", response["Content-Disposition"])
        self.assertEqual(self.client.get(reverse("profile-photo", args=[self.admin.profile.pk])).status_code, 404)

    def test_help_portrait_rejects_non_admin_inactive_and_missing_photos(self):
        url = reverse("help-admin-photo", args=[self.admin.profile.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.admin.profile.photo = "avatars/admin.png"
        self.admin.profile.save()
        with patch("django.db.models.fields.files.FieldFile.open", side_effect=FileNotFoundError):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.admin.is_active = False
        self.admin.save()
        self.assertEqual(self.client.get(url).status_code, 404)
        self.admin.is_active = True
        self.admin.save()
        self.admin.profile.roles.remove(self.admin_role)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.member.profile.photo = "avatars/member.png"
        self.member.profile.save()
        self.assertEqual(self.client.get(reverse("help-admin-photo", args=[self.member.profile.pk])).status_code, 404)

    def test_help_admin_list_tracks_role_removal_and_account_deactivation(self):
        self.admin.is_active = False
        self.admin.save()
        response = self.client.get(reverse("login_help"))
        self.assertNotContains(response, "Ada Admin")
        self.assertContains(response, "Zurzeit sind keine Administrator(en)")
        self.admin.is_active = True
        self.admin.save()
        self.admin.profile.roles.remove(self.admin_role)
        self.assertNotContains(self.client.get(reverse("login_help")), "Ada Admin")

    def test_help_admin_names_are_escaped(self):
        self.admin.profile.vulgo = "<script>alert(1)</script>"
        self.admin.profile.save()
        response = self.client.get(reverse("login_help"))
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    @patch("core.public_site.urlopen")
    def test_login_page_links_to_public_help_page(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://avfroburger.ch/"

        response = self.client.get(reverse("login"))

        self.assertContains(response, f'href="{reverse("login_help")}"')
        self.assertContains(response, "help-tile__title")

    @override_settings(PASSWORD_RESET_TIMEOUT=7200, SESSION_COOKIE_AGE=8 * 60 * 60)
    @patch("core.public_site.urlopen")
    def test_help_page_is_public_and_lists_sections(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://avfroburger.ch/"

        response = self.client.get(reverse("login_help"))

        self.assertEqual(response.status_code, 200)
        for heading in ("Erste Anmeldung", "Anmelden", "Passwort vergessen", "Häufige Probleme"):
            self.assertContains(response, heading)
        self.assertContains(response, "Er ist 2 Stunden gültig")
        self.assertContains(response, "Nach 8 Stunden ohne Aktivität")
        self.assertContains(response, f'href="{reverse("login")}"')

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen")
    def test_dashboard_uses_primary_public_site_url_when_reachable(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://test.avfroburger.ch/"
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="https://test.avfroburger.ch/"')
        self.assertContains(response, '?v=')
        self.assertContains(response, 'data-menu-toggle')
        self.assertContains(response, 'data-nav-overlay')
        self.assertNotContains(response, "mobile-nav__summary")

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen", side_effect=TimeoutError)
    def test_dashboard_falls_back_to_public_site_when_primary_times_out(self, _mock_urlopen):
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="https://avfroburger.ch/"')

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen")
    def test_login_page_uses_exact_primary_public_url(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://test.avfroburger.ch/"

        response = self.client.get(reverse("login"))

        self.assertContains(response, 'href="https://test.avfroburger.ch/"')

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen")
    def test_dashboard_sidebar_groups_navigation_below_dashboard(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://test.avfroburger.ch/"
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("dashboard"))

        self.assertContains(response, '<a href="/" class="nav__item nav__item--active">Dashboard</a>', html=False)
        self.assertContains(response, '<details class="nav__disclosure"', html=False)
        rendered = response.content.decode()
        self.assertLess(rendered.index("Dashboard</a>"), rendered.index('<details class="nav__disclosure"'))
        self.assertIn("Zur Webseite", rendered)
        self.assertNotIn("mobile-nav", rendered)

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen")
    def test_member_directory_marks_navigation_open_and_active(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://test.avfroburger.ch/"
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("member-directory"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<details class="nav__disclosure" open>', html=False)
        self.assertContains(response, 'class="nav__item nav__item--subtle nav__item--active">Mitglieder</a>', html=False)

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen")
    def test_event_list_marks_navigation_open(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://test.avfroburger.ch/"
        self.client.login(username="webx-ui", password="testpass123")

        response = self.client.get(reverse("event-list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<details class="nav__disclosure" open>', html=False)
        self.assertContains(response, "Anlässe")

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen")
    def test_dashboard_keeps_navigation_disclosure_closed_by_default(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://test.avfroburger.ch/"
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("dashboard"))

        rendered = response.content.decode()
        self.assertIn('<details class="nav__disclosure" open>', rendered)

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen")
    def test_administration_link_remains_permission_bound(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://test.avfroburger.ch/"

        self.client.login(username="member-ui", password="testpass123")
        member_response = self.client.get(reverse("dashboard"))
        self.client.logout()

        self.client.login(username="admin-ui", password="testpass123")
        admin_response = self.client.get(reverse("dashboard"))

        self.assertNotContains(member_response, "Administration")
        self.assertContains(admin_response, "Administration")

    def test_member_directory_defaults_to_name_ascending_and_vo_heading(self):
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("member-directory"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, ">v/o<", html=False)
        self.assertContains(response, 'aria-sort="ascending"', count=1)
        rendered = response.content.decode()
        self.assertLess(rendered.index("Aebi"), rendered.index("Mueller"))
        self.assertLess(rendered.index("Mueller"), rendered.index("Oeri"))

    def test_member_directory_supports_vulgo_descending(self):
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("member-directory"), {"sort": "vulgo", "direction": "desc"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '?sort=vulgo&direction=asc', html=False)
        rendered = response.content.decode()
        self.assertLess(rendered.index("Zeta"), rendered.index("Alpha"))

    def test_invalid_member_directory_sort_parameters_fall_back_safely(self):
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("member-directory"), {"sort": "email", "direction": "sideways"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="sort" value="name"', html=False)
        self.assertContains(response, 'name="direction" value="asc"', html=False)

    def test_document_hub_no_longer_renders_intro_card_copy(self):
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("document-hub"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Dokumentenverwaltung")
        self.assertNotContains(response, "zwei Schutzstufen")

    def test_profile_edit_renders_responsive_form_structure(self):
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("profile-edit", kwargs={"pk": self.member.profile.pk}))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "profile-form__grid")
        self.assertContains(response, "Speichern")

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen")
    def test_dashboard_links_profile_completion_notice_to_profile_edit(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://test.avfroburger.ch/"
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Profilvollständigkeit")
        self.assertContains(response, reverse("profile-edit", kwargs={"pk": self.member.profile.pk}))
        self.assertNotContains(response, "Zum Inhalt")

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen")
    def test_dashboard_shows_personal_profile_overview_for_regular_member(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://test.avfroburger.ch/"
        self.member.profile.academic_title = "MSc"
        self.member.profile.degree_program = "Biotechnology"
        self.member.profile.entry_year = 2022
        self.member.profile.entry_semester = "HS"
        self.member.profile.save()
        self.client.login(username="member-ui", password="testpass123")

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Biotechnology")
        self.assertContains(response, "MSc")
        self.assertContains(response, "2022 HS")
        self.assertContains(response, "v/o Newton")
        self.assertNotContains(response, "Mitgliederprofile")

    @override_settings(
        PUBLIC_WEBSITE_PRIMARY_URL="https://test.avfroburger.ch/",
        PUBLIC_WEBSITE_FALLBACK_URL="https://avfroburger.ch/",
    )
    @patch("core.public_site.urlopen")
    def test_admin_dashboard_still_shows_compact_metrics(self, mock_urlopen):
        mock_response = mock_urlopen.return_value.__enter__.return_value
        mock_response.status = 200
        mock_response.geturl.return_value = "https://test.avfroburger.ch/"
        self.client.login(username="admin-ui", password="testpass123")

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Mitgliederprofile")
        self.assertContains(response, "Sensible Dokumente")
        self.assertContains(response, "Systemübersicht")
