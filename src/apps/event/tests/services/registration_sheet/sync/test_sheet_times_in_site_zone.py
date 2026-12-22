"""The registration sheet's When Started / Last Updated are site time (settings.TIME_ZONE), not UTC."""

from datetime import UTC, datetime

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.authn.services.members.import_.workbook.parsing import parse_date
from apps.event.models import EventRegistration
from apps.event.services.registration_sheet_sync.plan.planner import _legacy_match
from apps.event.services.registration_sheet_sync.plan.schema import registration_fields, registration_values
from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket


@override_settings(TIME_ZONE="America/Los_Angeles")
class SheetTimesInSiteZoneTest(TestCase):
    def setUp(self):
        cache.clear()
        self.event = make_event()
        registration = make_registration(
            make_member(email="ada@example.com", first_name="Ada", last_name="Lovelace"),
            self.event,
            make_ticket(self.event),
        )
        self.registration = self.at(registration, created=datetime(2026, 12, 1, 1, 30, tzinfo=UTC))

    def at(self, registration, *, created, updated=None):
        EventRegistration.objects.filter(pk=registration.pk).update(created_at=created, updated_at=updated or created)
        return EventRegistration.objects.select_related("ticket").get(pk=registration.pk)

    def values(self):
        return registration_values(self.registration, self.event, 1, registration_fields(self.event))

    def test_evening_registration_shows_its_local_date_and_time(self):
        self.registration = self.at(
            self.registration,
            created=datetime(2026, 12, 1, 1, 30, tzinfo=UTC),
            updated=datetime(2026, 12, 1, 2, 45, tzinfo=UTC),
        )

        values = self.values()

        self.assertEqual(values["created_at"], "2026-11-30 17:30")
        self.assertEqual(values["updated_at"], "2026-11-30 18:45")

    def test_daylight_saving_time_is_applied(self):
        self.registration = self.at(self.registration, created=datetime(2026, 7, 1, 19, 0, tzinfo=UTC))

        self.assertEqual(self.values()["created_at"], "2026-07-01 12:00")

    def test_the_member_import_reads_the_same_instant_back(self):
        self.assertEqual(parse_date(self.values()["created_at"]), self.registration.created_at)

    def test_rows_from_the_earlier_exporter_in_utc_are_still_adopted(self):
        current = {str(self.registration.pk): self.values()}
        identity = {"primary_email": "ada@example.com", "ticket_type": "General Admission"}
        identity |= {"first_name": "Ada", "last_name": "Lovelace"}

        for shown in ("2026-12-01 01:30", "2026-11-30 17:30"):  # Earlier exporter (UTC), then as written now.
            with self.subTest(shown=shown):
                self.assertEqual(_legacy_match({**identity, "created_at": shown}, current), [str(self.registration.pk)])
        self.assertEqual(_legacy_match({**identity, "created_at": "2026-12-01 09:30"}, current), [])
