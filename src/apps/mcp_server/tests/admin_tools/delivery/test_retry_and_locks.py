from unittest.mock import patch

from django.db.models import QuerySet
from django.utils import timezone

from apps.core.models import BackgroundJob, EmailServiceConfig
from apps.mail.models import BouncedAddress, EmailCampaign, RecipientLog
from apps.mail.tests.admin.campaign.views.retry_duplicate_helpers import RetryDuplicateViewTestCase
from apps.mcp_server.tests.helpers import decide

from .support import DeliveryCase


class RetryDraftTests(DeliveryCase):
    """A retry draft resolves its audience only inside the queue lock; the approved state is checked there."""

    evidence = RetryDuplicateViewTestCase.evidence
    duplicate_url = RetryDuplicateViewTestCase.duplicate_url
    post_retry = RetryDuplicateViewTestCase.post_retry

    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.config = EmailServiceConfig.objects.create(
            name="Reviewed SES", is_active=True, provider="ses", from_email="retry-a@example.org", from_name="I2G"
        )
        source, _member, _contact = self.evidence()
        self.assertEqual(self.post_retry(source).status_code, 302)
        self.retry = EmailCampaign.objects.get(retry_source_campaign=source)
        self.target = {"channel": "email", "campaign_id": str(self.retry.pk)}

    def test_a_retry_draft_is_queued_after_approval(self):
        args = self.ok("get_campaign_status", self.target)["send_arguments"]
        self.assertEqual(args["recipient_count"], 1)
        self.assert_queued("send_email_campaign", args)
        self.assertEqual(RecipientLog.objects.filter(campaign=self.retry).count(), 1)

    def test_a_retry_the_policy_refuses_says_why(self):
        """The status names the policy's own reason (F-23), not a generic 'retry or SMS link settings' hint."""
        BouncedAddress.objects.update(suppressed_at=timezone.now())
        status = self.ok("get_campaign_status", self.target)
        self.assertEqual(
            status["blocked"],
            "This retry campaign cannot be sent: The retry address is no longer eligible. Review its retry settings "
            "in I2G Admin.",
        )
        self.assertNotIn("send_arguments", status)

    def test_a_retry_audience_change_after_approval_is_refused_in_the_lock(self):
        args = self.ok("get_campaign_status", self.target)["send_arguments"]
        decide(self.ok("send_email_campaign", args), self.admin)
        BouncedAddress.objects.update(suppressed_at=timezone.now())
        self.fails("send_email_campaign", args)
        self.retry.refresh_from_db()
        self.assertEqual(self.retry.status, "draft")
        self.assertFalse(RecipientLog.objects.filter(campaign=self.retry).exists())
        self.assertFalse(BackgroundJob.objects.exists())


class TargetLockTests(DeliveryCase):
    def test_send_locks_the_campaign_row_before_queueing(self):
        draft = EmailCampaign.objects.create(
            subject="I2G", body="Hi", audience_type="manual", manual_emails="one@example.org"
        )
        args = self.ok("get_campaign_status", {"channel": "email", "campaign_id": str(draft.pk)})["send_arguments"]
        decide(self.ok("send_email_campaign", args), self.admin)
        locked = []
        original = QuerySet.select_for_update

        def spy(queryset, *a, **kw):
            locked.append(queryset.model)
            return original(queryset, *a, **kw)

        with patch.object(QuerySet, "select_for_update", spy):
            self.assertEqual(self.ok("send_email_campaign", args)["status"], "queued")
        self.assertIn(EmailCampaign, locked)
