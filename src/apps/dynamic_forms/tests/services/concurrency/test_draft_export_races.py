"""Simultaneous draft saves and export requests on PostgreSQL: one draft per member, a bounded export queue."""

from collections import Counter
from unittest.mock import patch

from rest_framework.test import APIClient

from apps.dynamic_forms.constants import ExportStatus, ResponseStatus
from apps.dynamic_forms.models import DynamicFormExport, DynamicFormResponse
from apps.dynamic_forms.services.exports.requests import request_export
from apps.dynamic_forms.services.exports.requests.create import MAX_ACTIVE_PER_REQUESTER, TOO_MANY_ACTIVE
from apps.dynamic_forms.tests.helpers import make_admin, make_member, question

from .support import THREADS, PostgresRaceTestCase, guest_client, outcome, race

DISPATCH = "apps.dynamic_forms.services.exports.requests.create.dispatch_export"


class DraftRaceTests(PostgresRaceTestCase):
    def test_simultaneous_saves_keep_one_draft(self):
        form, version = self.publish([question()], access_mode="login_required", settings={"allow_save_resume": True})
        member = make_member(email="kim@example.com")
        url = self.url(form, "draft/")

        def save(index):
            client = APIClient()
            client.force_authenticate(member)
            body = {"version_id": str(version.pk), "answers": {"q_title": f"Draft {index}"}}
            return lambda: client.put(url, body, format="json")

        results = race([save(index) for index in range(THREADS)])
        self.assertEqual(Counter(map(outcome, results)), {(200, None): THREADS})
        drafts = DynamicFormResponse.objects.filter(form=form, member=member, status=ResponseStatus.DRAFT)
        self.assertEqual(drafts.count(), 1)
        self.assertIsNone(drafts.get().number)
        form.refresh_from_db()
        self.assertEqual(form.next_number, 1)


class ExportRequestRaceTests(PostgresRaceTestCase):
    def test_simultaneous_requests_never_exceed_the_active_limit(self):
        owner = make_admin(email="owner@example.com")
        form, version = self.publish([question()], owner=owner)
        self.assertEqual(outcome(self.submit_call(form, version, {"q_title": "A"}, guest_client())()), (201, None))

        def request():
            try:
                return request_export(form=form, actor=owner, fmt="csv", scope="all").status
            except ValueError as error:
                return str(error)

        attempts = MAX_ACTIVE_PER_REQUESTER + 3
        with patch(DISPATCH):
            results = Counter(race([request] * attempts))
        self.assertEqual(results, {ExportStatus.QUEUED: MAX_ACTIVE_PER_REQUESTER, TOO_MANY_ACTIVE: 3})
        self.assertEqual(DynamicFormExport.objects.filter(requested_by=owner).count(), MAX_ACTIVE_PER_REQUESTER)
