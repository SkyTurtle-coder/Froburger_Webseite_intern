from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from events.forms import EventForm
from events.models import Event


class EventDressCodeTests(TestCase):
    def setUp(self):
        start = timezone.now() + timedelta(days=30)
        self.event = Event.objects.create(title="Tenue-Test", slug="tenue-test", start=start,
                                         end=start + timedelta(hours=2), status="OFF", is_public=True,
                                         short_description="Test", location="Basel")

    def test_existing_or_unspecified_events_have_no_dress_code(self):
        self.assertEqual(self.event.dress_code, "")
        data = self.client.get(reverse("api-v1-event-detail", args=[self.event.slug])).json()
        self.assertEqual(data["dress_code_label"], "")

    def test_all_choices_reach_list_and_detail(self):
        for code, label in Event.DressCode.choices:
            if not code:
                continue
            self.event.dress_code = code
            self.event.save()
            self.event.refresh_from_db()
            detail = self.client.get(reverse("api-v1-event-detail", args=[self.event.slug])).json()
            self.assertEqual(detail["dress_code"], code)
            self.assertEqual(detail["dress_code_label"], label)
            response = self.client.get(reverse("api-v1-events-upcoming"))
            self.assertContains(response, '"dress_code": "' + code + '"')
            self.assertEqual(self.event.status, "OFF")

    def test_form_can_save_and_clear_dress_code(self):
        data = dict(title="Tenue-Test", start="2027-01-02T18:00", end="2027-01-02T20:00",
                    status="OFF", location="Basel", short_description="Test")
        for code in (Event.DressCode.LEGERE_COLOURS, ""):
            form = EventForm(data={**data, "dress_code": code}, instance=self.event)
            self.assertTrue(form.is_valid(), form.errors)
            form.save()
            self.event.refresh_from_db()
            self.assertEqual(self.event.dress_code, code)

    def test_invalid_dress_code_is_rejected(self):
        self.event.dress_code = "<script>"
        with self.assertRaises(ValidationError):
            self.event.full_clean()

    def test_private_events_remain_private(self):
        self.event.is_public = False
        self.event.dress_code = Event.DressCode.HOCHOFF
        self.event.save()
        self.assertEqual(self.client.get(reverse("api-v1-event-detail", args=[self.event.slug])).status_code, 404)
