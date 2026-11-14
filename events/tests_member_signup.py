import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from .member_signup import (ATTEMPT_LIMIT, BLOCK_SECONDS, DENIED_MESSAGE, NETWORK_FAILURE_THRESHOLD,
                            attempt_allowed, record_failure, window_keys)
from .models import Event, EventSignup, SignupAttemptWindow
from .signing import compute_signature
from .views import PublicEventDetailView


@override_settings(PUBLIC_EVENT_SIGNUP_SHARED_SECRET="member-test",
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class MemberSignupTests(TestCase):
    def setUp(self):
        cache.clear()
        start = timezone.now() + timedelta(days=10)
        self.event = Event.objects.create(title="Private", status="OFF", is_internal=True,
                                         is_public=True, start=start, end=start + timedelta(hours=2))
        self.member = User.objects.create_user("member").profile
        self.member.vulgo = "Alpha Beta"
        self.member.save()
        self.member.roles.add(Role.objects.get(code="BURSCH"))
        self.counter = 0

    def send(self, **changes):
        self.counter += 1
        payload = {"vulgo": "Alpha Beta", "pin": "1234", "attending": True, "values": {},
                   "client_key": "a" * 64}
        payload.update(changes)
        if payload.get("operation") == "read":
            payload.pop("attending")
            payload.pop("values")
        body = json.dumps(payload).encode()
        timestamp = str(int(timezone.now().timestamp()) + self.counter)
        return self.client.post(reverse("api-v1-event-signup", args=[self.event.slug]), data=body,
                                content_type="application/json", HTTP_X_AVF_TIMESTAMP=timestamp,
                                HTTP_X_AVF_SIGNATURE=compute_signature("member-test", self.event.slug, timestamp, body))

    def window(self, vulgo="", client="visitor"):
        return SignupAttemptWindow.objects.get(key=window_keys(client, vulgo)[1])

    def network(self, client="a" * 64):
        return SignupAttemptWindow.objects.get(key=window_keys(client)[0])

    def assert_duplicate(self, response):
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "duplicate_signup")

    def assert_denied(self, response):
        self.assertEqual(response.status_code, 403)
        body = response.json()
        self.assertEqual((body["success"], body["code"], body["message"]), (False, "member_signup_denied", DENIED_MESSAGE))
        self.assertLessEqual(set(body), {"success", "code", "message", "attempts_remaining", "locked_until", "retry_after"})

    def test_active_and_alt_members_and_normalization(self):
        for role in ("FUX", "BURSCH", "SENIOR", "CONSENIOR", "FUXMAJOR", "AKTUAR", "QUAESTOR", "ALTFROBURGER"):
            with self.subTest(role=role):
                self.member.roles.set([Role.objects.get(code=role)])
                response = self.send(vulgo="  ALPHA   beta ")
                self.assertEqual(response.status_code, 201, response.content)
                signup = EventSignup.objects.get(event=self.event)
                self.assertEqual(signup.member_profile_id, self.member.pk)
                signup.delete()

    def test_unknown_duplicate_and_ineligible_have_same_response(self):
        self.assert_denied(self.send(vulgo="Unknown"))
        self.assertEqual(self.send().status_code, 201)
        self.member.roles.set([Role.objects.get(code="EHRENPHILISTER")])
        self.assert_denied(self.send())

    def test_double_submission_by_member_is_explained_and_not_counted(self):
        self.assertEqual(self.send().status_code, 201)
        for _ in range(6):
            self.assert_duplicate(self.send())
        self.assertEqual(self.network().failed_attempts, 0)
        self.assertFalse(SignupAttemptWindow.objects.filter(key=window_keys("a" * 64, "Alpha Beta")[1]).exists())
        self.assertEqual(self.send(operation="read").status_code, 200)

    def test_excluded_roles(self):
        for role in ("ADMIN", "WEB_X", "EHRENPHILISTER", "AF_PRAESIDENT"):
            self.member.roles.set([Role.objects.get(code=role)])
            self.assert_denied(self.send())

    def test_disabled_exited_and_deceased(self):
        self.member.user.is_active = False
        self.member.user.save()
        self.assert_denied(self.send())
        self.member.user.is_active = True
        self.member.user.save()
        for field, value in (("death_date", timezone.now().date()), ("exit_year", 2025), ("exit_semester", "HS")):
            setattr(self.member, field, value)
            self.member.save()
            self.assert_denied(self.send())
            setattr(self.member, field, "" if field == "exit_semester" else None)
        self.member.save()

    def test_ambiguous_vulgo_denied(self):
        other = User.objects.create_user("other").profile
        other.vulgo = "alpha  beta"
        other.save()
        self.assert_denied(self.send())

    def test_rename_does_not_allow_duplicate_and_pin_still_works(self):
        self.assertEqual(self.send().status_code, 201)
        self.member.vulgo = "Gamma"
        self.member.save()
        self.assert_duplicate(self.send(vulgo="Gamma"))
        self.assertEqual(EventSignup.objects.count(), 1)
        self.assert_denied(self.send(vulgo="Gamma", operation="read", pin="9999"))
        self.assertEqual(self.send(vulgo="Gamma", operation="read").status_code, 200)
        self.assertEqual(self.send(vulgo="Gamma", operation="update", attending=False).status_code, 200)
        self.assertFalse(EventSignup.objects.get().attending)

    def test_legacy_binding_requires_existing_pin(self):
        signup = EventSignup(event=self.event, vulgo="Alpha Beta", attending=True)
        signup.set_pin("5678")
        signup.save()
        self.assert_denied(self.send(operation="read"))
        signup.refresh_from_db()
        self.assertIsNone(signup.member_profile_id)
        self.assertEqual(self.send(operation="read", pin="5678").status_code, 200)
        signup.refresh_from_db()
        self.assertEqual(signup.member_profile_id, self.member.pk)

    def test_revoked_member_cannot_read_or_update(self):
        self.assertEqual(self.send().status_code, 201)
        self.member.roles.clear()
        for operation in ("read", "update"):
            self.assert_denied(self.send(operation=operation))

    def test_internal_payload_shows_public_participants_and_disables_cache(self):
        self.assertEqual(self.send().status_code, 201)
        EventSignup.objects.create(event=self.event, vulgo="Hidden", attending=True, is_public=False)
        deleted = EventSignup.objects.create(event=self.event, vulgo="Deleted", attending=True)
        deleted.delete()
        response = self.client.get(reverse("api-v1-event-detail", args=[self.event.slug]))
        self.assertEqual(len(response.json()["signups"]), 1)
        self.assertEqual(response.json()["signups"][0]["vulgo"], "Alpha Beta")
        self.assertNotIn(b"pin_hash", response.content)
        self.assertIn("no-store", response["Cache-Control"])

    def test_direct_public_form_cannot_bypass_policy(self):
        request = RequestFactory().post("/", {"vulgo": "Unknown", "pin": "1234", "attending": "True"})
        response = PublicEventDetailView.as_view()(request, slug=self.event.slug)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(EventSignup.objects.exists())

    def test_normal_events_remain_open_to_external_vulgos(self):
        self.event.is_internal = False
        self.event.save()
        self.assertEqual(self.send(vulgo="External").status_code, 201)
        detail = self.client.get(reverse("api-v1-event-detail", args=[self.event.slug])).json()
        self.assertEqual(detail["signups"][0]["vulgo"], "External")

    def test_legacy_internal_status_is_restricted(self):
        Event.objects.filter(pk=self.event.pk).update(status="INTERN", is_internal=False)
        self.assert_denied(self.send(vulgo="Unknown"))

    def test_rate_limit_counts_failures_across_operations_and_cache_resets(self):
        self.assertEqual(self.send().status_code, 201)
        for operation in ("read", "update", "read", "update", "read"):
            self.assert_denied(self.send(operation=operation, pin="bad"))
            cache.clear()
        self.assert_denied(self.send(operation="read"))
        self.assertEqual(self.network().attempts, 6)
        SignupAttemptWindow.objects.update(blocked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.send(operation="read").status_code, 200)

    def test_unsigned_request_denied(self):
        response = self.client.post(reverse("api-v1-event-signup", args=[self.event.slug]),
                                    data=json.dumps({"vulgo": "Alpha Beta"}), content_type="application/json")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(EventSignup.objects.exists())

    def test_non_ascii_signature_is_rejected_without_server_error(self):
        response = self.client.post(reverse("api-v1-event-signup", args=[self.event.slug]),
                                    data=json.dumps({"vulgo": "Alpha Beta"}), content_type="application/json",
                                    HTTP_X_AVF_TIMESTAMP=str(int(timezone.now().timestamp())),
                                    HTTP_X_AVF_SIGNATURE="ä" * 64)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(EventSignup.objects.exists())

    @override_settings(PUBLIC_WORDPRESS_SITE_URL="https://www.example.test")
    def test_internal_event_links_to_wordpress_signup_form(self):
        response = PublicEventDetailView.as_view()(RequestFactory().get("/"), slug=self.event.slug).render()
        self.assertContains(response, f'href="https://www.example.test/anlaesse/{self.event.slug}/#anmelden"')
        self.assertNotContains(response, "#anmelden#")
        self.assertNotContains(response, 'name="pin"')

    def test_invalid_fields_do_not_provide_a_membership_lookup(self):
        for number, changes in enumerate(({"pin": "bad"}, {"attending": "bad"}, {"operation": "lookup"}, {"extra": "bad"})):
            self.assert_denied(self.send(client_key=f"{number:064x}", **changes))
            self.assert_denied(self.send(vulgo="Unknown", client_key=f"{number:064x}", **changes))

    def test_member_cannot_claim_another_profiles_linked_signup(self):
        other = User.objects.create_user("other").profile
        signup = EventSignup(event=self.event, vulgo="Alpha Beta", attending=True, member_profile=other)
        signup.set_pin("1234")
        signup.save()
        self.assert_denied(self.send(operation="read"))

    def test_pin_lock_has_same_public_error(self):
        self.assertEqual(self.send().status_code, 201)
        for _ in range(5):
            self.assert_denied(self.send(operation="read", pin="9999"))
        self.assert_denied(self.send(operation="read"))

    def test_fifth_failure_blocks_valid_vulgos_without_querying_members(self):
        for _ in range(4):
            self.assert_denied(self.send(vulgo="Unknown"))
        self.assertIsNone(self.window("Unknown", "a" * 64).blocked_until)
        before = timezone.now()
        self.assert_denied(self.send(vulgo="Unknown"))
        window = self.window("Unknown", "a" * 64)
        self.assertGreaterEqual(window.blocked_until, before + timedelta(seconds=30))
        self.assertEqual(window.penalty_level, 1)
        with patch("events.public_views.resolve_member") as resolve:
            self.assert_denied(self.send(vulgo=" unknown "))
            self.assert_denied(self.send(vulgo="Unknown", operation="read"))
            resolve.assert_not_called()
        window.refresh_from_db()
        self.assertEqual(window.failed_attempts, 0)
        self.assertEqual(self.network().attempts, 5)
        self.assertIsNone(self.network().blocked_until)

    def test_denials_report_remaining_attempts_and_lock_end(self):
        for expected in (4, 3, 2, 1):
            body = self.send(vulgo="Unknown").json()
            self.assertEqual(body["attempts_remaining"], expected)
            self.assertNotIn("locked_until", body)
        before = timezone.now().timestamp()
        for _ in range(2):
            # The locking attempt and every attempt during the lock look the same.
            body = self.send(vulgo="Unknown").json()
            self.assertEqual(body["attempts_remaining"], 0)
            self.assertGreaterEqual(body["locked_until"], int(before) + 30)
            self.assertLessEqual(body["locked_until"], timezone.now().timestamp() + 31)
            self.assertTrue(1 <= body["retry_after"] <= 30)

    def test_internal_pin_lock_reports_the_longer_lock(self):
        self.assertEqual(self.send().status_code, 201)
        for expected in (4, 3, 2, 1):
            self.assertEqual(self.send(operation="read", pin="9999").json()["attempts_remaining"], expected)
        body = self.send(operation="read", pin="9999").json()
        self.assertEqual(body["attempts_remaining"], 0)
        # 15 minutes for the signup's PIN, not only the 30 second visitor lock.
        self.assertGreater(body["retry_after"], 800)

    def test_one_visitors_lock_does_not_block_others_on_the_same_network(self):
        for _ in range(5):
            self.assert_denied(self.send(vulgo="Unknown"))
        self.assert_denied(self.send(vulgo="Unknown"))
        # Same address (shared WLAN), different member: unaffected.
        self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.send(operation="read").status_code, 200)

    def test_rotating_vulgos_locks_the_whole_network(self):
        for number in range(NETWORK_FAILURE_THRESHOLD):
            self.assert_denied(self.send(vulgo="Missing" + str(number)))
        network = self.network()
        self.assertIsNotNone(network.blocked_until)
        self.assertEqual(network.penalty_level, 1)
        with patch("events.public_views.resolve_member") as resolve:
            self.assert_denied(self.send())
            self.assert_denied(self.send(vulgo="Fresh"))
            resolve.assert_not_called()
        self.assertEqual(self.send(client_key="b" * 64).status_code, 201)

    def test_progressive_durations_expiry_and_maximum(self):
        now = timezone.now()
        with patch("events.member_signup.timezone") as clock, \
                patch("events.member_signup.NETWORK_FAILURE_THRESHOLD", 10 ** 6):
            for duration in (*BLOCK_SECONDS, BLOCK_SECONDS[-1]):
                clock.now.return_value = now
                for _ in range(5):
                    self.assertTrue(attempt_allowed("visitor"))
                    record_failure("visitor")
                window = self.window()
                self.assertEqual(window.blocked_until, now + timedelta(seconds=duration))
                self.assertFalse(attempt_allowed("visitor"))
                # Retrying during a block must not move its deadline or tier.
                record_failure("visitor")
                window.refresh_from_db()
                self.assertEqual(window.blocked_until, now + timedelta(seconds=duration))
                now = window.blocked_until

    def test_escalation_resets_only_after_quiet_period(self):
        now = timezone.now()
        with patch("events.member_signup.timezone") as clock:
            clock.now.return_value = now
            for _ in range(5):
                self.assertTrue(attempt_allowed("visitor"))
                record_failure("visitor")
            clock.now.return_value = now + timedelta(seconds=30)
            self.assertTrue(attempt_allowed("visitor"))
            self.assertEqual(self.window().penalty_level, 1)
            clock.now.return_value = now + timedelta(seconds=30, days=1)
            self.assertTrue(attempt_allowed("visitor"))
            # The expired visitor window is cleaned up entirely; the ladder restarts.
            self.assertFalse(SignupAttemptWindow.objects.filter(key=window_keys("visitor")[1]).exists())
            for _ in range(5):
                record_failure("visitor")
            self.assertEqual(self.window().blocked_until, clock.now.return_value + timedelta(seconds=30))

    def test_success_does_not_erase_failed_attempts(self):
        for _ in range(4):
            self.assert_denied(self.send(vulgo="Unknown"))
        self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.window("Unknown", "a" * 64).failed_attempts, 4)
        self.assertEqual(self.network().failed_attempts, 4)
        self.assert_denied(self.send(vulgo="Unknown"))
        self.assertIsNotNone(self.window("Unknown", "a" * 64).blocked_until)

    def test_lock_applies_across_events(self):
        for _ in range(5):
            self.assert_denied(self.send(vulgo="Unknown"))
        start = timezone.now() + timedelta(days=10)
        self.event = Event.objects.create(title="Other", status="OFF", is_internal=True,
                                         is_public=True, start=start, end=start)
        with patch("events.public_views.resolve_member") as resolve:
            self.assert_denied(self.send(vulgo="Unknown"))
            resolve.assert_not_called()

    def test_cleanup_preserves_escalation_and_general_limit_remains(self):
        now = timezone.now()
        with patch("events.member_signup.timezone") as clock:
            clock.now.return_value = now
            for _ in range(5):
                self.assertTrue(attempt_allowed("visitor"))
                record_failure("visitor")
            SignupAttemptWindow.objects.update(expires_at=now - timedelta(days=2))
            self.assertTrue(attempt_allowed("other"))
            self.assertEqual(SignupAttemptWindow.objects.count(), 3)
            for _ in range(ATTEMPT_LIMIT - 1):
                self.assertTrue(attempt_allowed("other"))
            self.assertFalse(attempt_allowed("other"))
            clock.now.return_value = now + timedelta(days=3)
            self.assertTrue(attempt_allowed("new"))
            self.assertEqual(SignupAttemptWindow.objects.count(), 1)
