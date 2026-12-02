"""Discarding an import someone else already applied does not claim that nothing was written (audit s01-03)."""

from django.contrib.messages import get_messages
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from apps.authn.models import Member, MemberImportBatch
from apps.authn.tests.services.members.import_sheets import build_sheet

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class DiscardAppliedBatchTests(TestCase):
    def setUp(self):
        cache.clear()
        admin = Member.objects.create_superuser(
            password="StrongPass123!", first_name="I2G", last_name="Admin", is_active=True
        )
        self.client.force_login(admin)
        sheet = build_sheet(["Primary Email", "First Name", "Last Name"], [["new@example.com", "New", "Person"]])
        self.client.post(
            reverse("admin:authn_member_import_excel"),
            {
                "excel_file": SimpleUploadedFile("members.xlsx", sheet.getvalue(), content_type=XLSX),
                "mode": "update_existing",
            },
        )
        self.batch = MemberImportBatch.objects.get()

    def _messages(self, response):
        return [str(m) for m in get_messages(response.wsgi_request)]

    def test_discarding_a_batch_in_review_says_nothing_was_written(self):
        response = self.client.post(reverse("admin:authn_member_import_discard", args=[self.batch.pk]))
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.status, MemberImportBatch.Status.DISCARDED)
        self.assertIn("Nothing was written", " ".join(self._messages(response)))

    def test_discarding_an_applied_batch_leaves_it_applied_and_says_so(self):
        MemberImportBatch.objects.filter(pk=self.batch.pk).update(status=MemberImportBatch.Status.APPLIED)
        response = self.client.post(reverse("admin:authn_member_import_discard", args=[self.batch.pk]))
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.status, MemberImportBatch.Status.APPLIED)
        text = " ".join(self._messages(response))
        self.assertNotIn("Nothing was written", text)
        self.assertIn("already applied", text)
