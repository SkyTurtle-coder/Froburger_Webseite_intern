import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from .forms import EventSignupColumnForm, EventSignupManageForm, EventSignupPublicForm
from .models import Event, EventSignup, EventSignupColumn, SignupAttemptWindow
from .signing import compute_signature


@override_settings(PUBLIC_EVENT_SIGNUP_SHARED_SECRET="deadline-tests",
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SignupDeadlineTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now = timezone.now()
        self.event = Event.objects.create(
            title="Teilprogramme", short_description="Test", location="Basel", status="OFF", is_public=True,
            start=self.now + timedelta(days=3), end=self.now + timedelta(days=3, hours=2),
            signup_deadline_at=self.now + timedelta(days=2),
        )
        self.closed = EventSignupColumn.objects.create(
            event=self.event, label="Mittagessen", field_type="checkbox", is_required=True, is_public=True,
            signup_deadline_at=self.now - timedelta(minutes=1),
        )
        self.open = EventSignupColumn.objects.create(event=self.event, label="Festakt", field_type="checkbox", is_public=True)
        self.signup = EventSignup(event=self.event, vulgo="Newton", attending=True,
                                  values={self.closed.key: True, self.open.key: False, "inactive": "retain"})
        self.signup.set_pin("1234")
        self.signup.save()
        self.counter = 0

    def send(self, **changes):
        self.counter += 1
        payload = {"vulgo": "New", "pin": "1234", "attending": True, "values": {}, "client_key": "a" * 64}
        payload.update(changes)
        if payload.get("operation") == "read":
            payload.pop("attending")
            payload.pop("values")
        body = json.dumps(payload).encode()
        timestamp = str(int(timezone.now().timestamp()) + self.counter)
        return self.client.post(reverse("api-v1-event-signup", args=[self.event.slug]), data=body,
                                content_type="application/json", HTTP_X_AVF_TIMESTAMP=timestamp,
                                HTTP_X_AVF_SIGNATURE=compute_signature("deadline-tests", self.event.slug, timestamp, body))

    def test_effective_deadline_and_exact_boundary(self):
        self.assertEqual(self.open.signup_deadline, self.event.signup_deadline)
        self.open.signup_deadline_at = self.event.signup_deadline + timedelta(days=1)
        self.assertEqual(self.open.signup_deadline, self.event.signup_deadline)
        self.open.signup_deadline_at = self.now
        with patch("events.models.timezone.now", return_value=self.now - timedelta(microseconds=1)):
            self.assertFalse(self.open.is_signup_closed)
        with patch("events.models.timezone.now", return_value=self.now):
            self.assertTrue(self.open.is_signup_closed)

    def test_detail_exposes_deadlines_and_keeps_existing_answers(self):
        response = self.client.get(reverse("api-v1-event-detail", args=[self.event.slug]))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        columns = {column["key"]: column for column in data["signup_columns"]}
        self.assertTrue(columns[self.closed.key]["signup_closed"])
        self.assertFalse(columns[self.open.key]["signup_closed"])
        self.assertEqual(columns[self.open.key]["signup_deadline"], timezone.localtime(self.event.signup_deadline).isoformat())
        self.assertTrue(data["signups"][0]["values"][self.closed.key])

    def test_new_signup_can_skip_closed_required_program(self):
        response = self.send(values={self.open.key: True})
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(EventSignup.objects.get(vulgo="New").values, {self.closed.key: False, self.open.key: True})

    def test_tampered_new_closed_selection_is_rejected(self):
        for value in (True, "1", "yes", 2, [], {}):
            with self.subTest(value=value):
                response = self.send(values={self.closed.key: value})
                self.assertEqual(response.status_code, 409, response.content)
                self.assertEqual(response.json()["code"], "field_closed")
        self.assertFalse(EventSignup.objects.filter(vulgo="New").exists())

    def test_omitted_closed_answer_is_preserved_when_editing_open_program(self):
        response = self.send(operation="update", vulgo="Newton", values={self.open.key: True})
        self.assertEqual(response.status_code, 200, response.content)
        self.signup.refresh_from_db()
        self.assertEqual(self.signup.values, {self.closed.key: True, self.open.key: True, "inactive": "retain"})

    def test_explicit_same_locked_answer_is_allowed(self):
        response = self.send(operation="update", vulgo="Newton", values={self.closed.key: "1", self.open.key: True})
        self.assertEqual(response.status_code, 200, response.content)

    def test_closed_answer_cannot_be_removed_and_no_partial_save(self):
        response = self.send(operation="update", vulgo="Newton", values={self.closed.key: False, self.open.key: True})
        self.assertEqual(response.status_code, 409)
        self.signup.refresh_from_db()
        self.assertTrue(self.signup.values[self.closed.key])
        self.assertFalse(self.signup.values[self.open.key])

    def test_overall_absence_cannot_cancel_closed_booking(self):
        response = self.send(operation="update", vulgo="Newton", attending=False)
        self.assertEqual(response.status_code, 409)
        self.signup.refresh_from_db()
        self.assertTrue(self.signup.attending)

    def test_saved_no_cannot_be_changed_to_yes_after_deadline(self):
        self.signup.values[self.closed.key] = False
        self.signup.save()
        response = self.send(operation="update", vulgo="Newton", values={self.closed.key: True})
        self.assertEqual(response.status_code, 409)

    def test_read_keeps_closed_values(self):
        response = self.send(operation="read", vulgo="Newton")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["signup"]["values"][self.closed.key])

    def test_overall_deadline_still_closes_everything(self):
        self.event.signup_deadline_at = self.now - timedelta(seconds=1)
        self.event.save()
        self.assertEqual(self.send().json()["code"], "signup_closed")

    def test_deadline_expiring_after_page_load_is_checked_on_post(self):
        self.closed.signup_deadline_at = self.now + timedelta(minutes=1)
        self.closed.save()
        self.assertFalse(self.closed.is_signup_closed)
        with patch("events.models.timezone.now", return_value=self.now + timedelta(minutes=1)):
            self.assertEqual(self.send(values={self.closed.key: True}).json()["code"], "field_closed")

    def test_internal_deadline_error_does_not_count_as_bruteforce(self):
        self.event.is_internal = True
        self.event.save()
        profile = User.objects.create_user("newton").profile
        profile.vulgo = "Newton"
        profile.save()
        profile.roles.add(Role.objects.get(code="BURSCH"))
        self.signup.member_profile = profile
        self.signup.save()
        for _ in range(6):
            response = self.send(operation="update", vulgo="Newton", values={self.closed.key: False})
            self.assertEqual(response.json()["code"], "field_closed")
        self.assertFalse(SignupAttemptWindow.objects.filter(failed_attempts__gt=0).exists())
        self.assertFalse(SignupAttemptWindow.objects.filter(blocked_until__isnull=False).exists())
        self.assertEqual(self.send(operation="read", vulgo="Newton").status_code, 200)

    def test_text_select_and_textarea_are_preserved_and_protected(self):
        for field_type in ("text", "textarea", "select"):
            with self.subTest(field_type=field_type):
                self.closed.field_type = field_type
                self.closed.field_options = "Vegi\nFleisch"
                self.closed.save()
                self.signup.values[self.closed.key] = "Vegi"
                self.signup.save()
                self.assertEqual(self.send(operation="update", vulgo="Newton").status_code, 200)
                self.signup.refresh_from_db()
                self.assertEqual(self.signup.values[self.closed.key], "Vegi")
                self.assertEqual(self.send(operation="update", vulgo="Newton", values={self.closed.key: "Fleisch"}).status_code, 409)

    def test_native_public_form_blocks_closed_selection(self):
        data = {"vulgo": "New", "pin": "1234", "attending": "True", f"col_{self.open.key}": "on"}
        form = EventSignupPublicForm(data, event=self.event)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.build_values()[self.closed.key])
        self.assertTrue(form.fields[f"col_{self.closed.key}"].disabled)
        form = EventSignupPublicForm({**data, f"col_{self.closed.key}": "on"}, event=self.event)
        self.assertFalse(form.is_valid())

    def test_organizer_can_change_closed_answers(self):
        form = EventSignupManageForm({"signup_id": self.signup.pk, "vulgo": "Newton", "attending": "True"},
                                    event=self.event, signup=self.signup)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.fields[f"col_{self.closed.key}"].disabled)
        self.assertFalse(form.build_values()[self.closed.key])

    def test_editor_accepts_optional_local_deadline(self):
        data = {"label": "Essen", "field_type": "checkbox", "sort_order": "10", "signup_deadline_at": "2026-11-25T18:30"}
        form = EventSignupColumnForm(data, instance=EventSignupColumn(event=self.event))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(timezone.localtime(form.cleaned_data["signup_deadline_at"]).strftime("%H:%M"), "18:30")
        form = EventSignupColumnForm({**data, "signup_deadline_at": ""}, instance=EventSignupColumn(event=self.event))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["signup_deadline_at"])
