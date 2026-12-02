"""Members → Import confirm/result pages: an expired review imports nothing, problems block confirming."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.authn.models import ContactEmail, Member, MemberImportBatch
from apps.authn.tests.services.members.import_.helpers import HEADERS, ImportTestCase, row, upload

VIEWS = "apps.authn.admin.members.import_.confirm_views"


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class MemberImportConfirmEdgeTests(ImportTestCase):
    def setUp(self):
        super().setUp()
        self.admin_user = Member.objects.create_superuser(
            password="StrongPass123!", first_name="I2G", last_name="Admin"
        )
        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse("admin:authn_member_import_excel"),
            {
                "excel_file": upload(HEADERS, [row("fresh@example.com", First_Name="Fresh", Last_Name="Person")]),
                "mode": "update_existing",
            },
        )
        self.assertEqual(
            response.status_code, 302, getattr(response, "context", None) and response.context["form"].errors
        )
        self.batch = MemberImportBatch.objects.order_by("-created_at").first()

    def url(self, name):
        return reverse(f"admin:authn_member_import_{name}", args=[self.batch.pk])

    def confirm(self):
        self.batch.refresh_from_db()
        return self.client.post(
            self.url("confirm"), {"confirmation_text": "import", "version": self.batch.choices_version}
        )

    def expire(self):
        MemberImportBatch.objects.filter(pk=self.batch.pk).update(expires_at=timezone.now() - timedelta(minutes=1))

    def test_expired_review_cannot_be_confirmed(self):
        self.expire()

        response = self.confirm()

        self.assertRedirects(response, self.url("result"), fetch_redirect_response=False)
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.status, "expired")
        self.assertFalse(ContactEmail.objects.filter(email_address="fresh@example.com").exists())

    def test_viewing_the_result_of_an_expired_review_marks_it_expired(self):
        self.expire()

        response = self.client.get(self.url("result"))

        self.assertEqual(response.status_code, 200)
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.status, "expired")

    def test_problems_in_the_review_block_confirming(self):
        with patch(f"{VIEWS}.review_sections", return_value={"problems": ["Row 2: duplicate address"]}):
            response = self.confirm()

        self.assertRedirects(response, self.url("review"), fetch_redirect_response=False)
        self.assertIn(
            "Fix the problems listed at the top of the review before you confirm.",
            [str(message) for message in get_messages(response.wsgi_request)],
        )
        self.assertFalse(ContactEmail.objects.filter(email_address="fresh@example.com").exists())

    def test_apply_that_lost_to_another_request_reports_already_applied(self):
        with patch(f"{VIEWS}.apply_batch", return_value=SimpleNamespace(status="already", message="")) as apply:
            response = self.confirm()

        apply.assert_called_once()
        self.assertRedirects(response, self.url("result"), fetch_redirect_response=False)
        self.assertIn(
            "This import was already applied or discarded.",
            [str(message) for message in get_messages(response.wsgi_request)],
        )

    def test_failed_apply_returns_to_the_review_with_the_reason(self):
        failed = SimpleNamespace(status="failed", message="Row 2 could not be written.")
        with patch(f"{VIEWS}.apply_batch", return_value=failed):
            response = self.confirm()

        self.assertRedirects(response, self.url("review"), fetch_redirect_response=False)
        self.assertIn(
            "Nothing was imported. Row 2 could not be written.",
            [str(message) for message in get_messages(response.wsgi_request)],
        )
