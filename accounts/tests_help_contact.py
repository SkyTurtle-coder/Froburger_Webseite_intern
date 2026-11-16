from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail, signing
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .help_contact import FORM_SALT, HelpContactForm, consume_limits, new_form_token, rate_key
from .models import HelpContactLimit, Role


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   DEFAULT_FROM_EMAIL="portal@example.com",
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class HelpContactTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("help-admin", email="secret-admin@example.com")
        self.admin.profile.first_name = "Anna"
        self.admin.profile.last_name = "Muster"
        self.admin.profile.vulgo = "Atlas"
        self.admin.profile.save()
        self.admin.profile.roles.add(Role.objects.get(code="ADMIN"))
        self.other = User.objects.create_user("not-admin", email="other@example.com")
        self.url = reverse("login_help")

    def payload(self, **changes):
        form = HelpContactForm()
        data = {"administrator": next(iter(form.recipients)), "name": "Test Person",
                "email": "reply@example.com", "message": "Bitte helft mir beim Anmelden.",
                "token": form.initial["token"], "website": ""}
        data.update(changes)
        return data

    def test_public_form_contains_names_but_no_recipient_address(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Anna Muster v/o Atlas")
        self.assertNotContains(response, self.admin.email)
        self.assertNotContains(response, "mailto:")
        self.assertIn("no-store", response["Cache-Control"])

    def test_send_only_to_selected_current_admin_with_safe_sender(self):
        response = self.client.post(self.url, self.payload(to=self.other.email, cc=self.other.email))
        self.assertRedirects(response, self.url + "#kontakt")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [self.admin.email])
        self.assertEqual(message.cc, [])
        self.assertEqual(message.from_email, "portal@example.com")
        self.assertEqual(message.reply_to, ["reply@example.com"])
        self.assertEqual(message.content_subtype, "plain")
        self.assertIn("Test Person", message.body)

    def test_multiple_admins_selects_exactly_one(self):
        self.other.profile.roles.add(Role.objects.get(code="ADMIN"))
        form = HelpContactForm()
        selected = next(key for key, profile in form.recipients.items() if profile.user_id == self.other.pk)
        self.client.post(self.url, self.payload(administrator=selected))
        self.assertEqual(mail.outbox[0].to, [self.other.email])

    def test_tampered_selection_cannot_become_arbitrary_recipient(self):
        response = self.client.post(self.url, self.payload(administrator="victim@example.com"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_role_removed_after_render_is_rejected(self):
        data = self.payload()
        self.admin.profile.roles.clear()
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_inactive_admin_is_not_selectable(self):
        data = self.payload()
        self.admin.is_active = False
        self.admin.save()
        self.assertEqual(self.client.post(self.url, data).status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(self.url, self.payload()).status_code, 403)
        client.get(self.url)
        response = client.post(self.url, self.payload(), HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 302)

    def test_replay_sends_only_one_email_even_from_another_ip(self):
        data = self.payload()
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(self.client.post(self.url, data, REMOTE_ADDR="192.0.2.3").status_code, 400)
        self.assertEqual(len(mail.outbox), 1)

    def test_three_messages_per_ip_then_cooldown_and_cache_clear_does_not_reset(self):
        from django.core.cache import cache
        for _ in range(3):
            self.assertEqual(self.client.post(self.url, self.payload()).status_code, 302)
            cache.clear()
        self.assertEqual(self.client.post(self.url, self.payload()).status_code, 400)
        self.assertEqual(len(mail.outbox), 3)
        HelpContactLimit.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.post(self.url, self.payload()).status_code, 302)

    def test_invalid_attempts_are_limited(self):
        for _ in range(10):
            self.assertEqual(self.client.post(self.url, self.payload(email="bad")).status_code, 400)
        self.assertEqual(self.client.post(self.url, self.payload()).status_code, 429)
        self.assertEqual(len(mail.outbox), 0)

    def test_global_and_recipient_limits_cannot_be_bypassed_by_new_ips(self):
        for identity in ("send-global", f"recipient:{self.admin.profile.pk}"):
            with self.subTest(identity=identity):
                HelpContactLimit.objects.all().delete()
                HelpContactLimit.objects.create(key=rate_key(identity), attempts=100,
                                               expires_at=timezone.now() + timedelta(hours=1))
                self.assertEqual(self.client.post(self.url, self.payload(), REMOTE_ADDR="192.0.2.9").status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_expired_and_forged_tokens_and_honeypot(self):
        with patch("django.core.signing.time.time", return_value=timezone.now().timestamp() - 7200):
            expired = new_form_token()
        for changes in ({"token": "forged"}, {"token": expired}, {"website": "spam"}):
            self.assertEqual(self.client.post(self.url, self.payload(**changes)).status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_headers_and_oversized_message(self):
        for changes in ({"email": "a@example.com\r\nBcc: victim@example.com"}, {"message": "x" * 5001}):
            self.assertEqual(self.client.post(self.url, self.payload(**changes)).status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_smtp_failure_never_exposes_destination(self):
        with patch("accounts.help_contact.EmailMessage.send", side_effect=RuntimeError(self.admin.email)):
            response = self.client.post(self.url, self.payload())
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "momentan nicht gesendet", status_code=400)
        self.assertNotContains(response, self.admin.email, status_code=400)
        self.assertNotContains(response, "RuntimeError", status_code=400)

    def test_no_destination_disables_form(self):
        self.admin.email = ""
        self.admin.save()
        response = self.client.get(self.url)
        self.assertContains(response, "momentan nicht verfügbar")
        self.assertNotContains(response, "Nachricht senden")
