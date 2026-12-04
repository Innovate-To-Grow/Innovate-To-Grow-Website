"""A retry campaign stays bound to its one reviewed address: every way of widening or retargeting it is refused.

Each case names the rule it trips, so a campaign refused for the wrong reason (say, a missing snapshot) cannot pass
for a refusal of the audience change under test.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import TestCase

from apps.event.tests.helpers import make_member
from apps.mail.models import EmailCampaign
from apps.mail.tests.services.campaigns.retry.helpers import make_retry_campaign


class RetryShapeTests(TestCase):
    def setUp(self):
        self.retry, self.source, self.member, _row, self.config = make_retry_campaign()

    def new_retry(self, **changes):
        fields = {
            "subject": "Second retry",
            "audience_type": "manual",
            "manual_emails": "retry-worker@example.com",
            "retry_source_campaign": self.source,
            "retry_address": "retry-worker@example.com",
            "retry_email_config": self.config,
            "retry_sending_provider": self.config.provider,
            "retry_from_email": self.config.from_email,
        }
        return EmailCampaign(**{**fields, **changes})

    def assert_shape_refused(self, message, **changes):
        with self.assertRaisesMessage(ValidationError, message):
            self.new_retry(**changes).save()
        self.assertEqual(EmailCampaign.objects.filter(retry_source_campaign=self.source).count(), 1)

    def assert_stored_refused(self, message, **changes):
        campaign = EmailCampaign.objects.get(pk=self.retry.pk)
        for field, value in changes.items():
            setattr(campaign, field, value)
        with self.assertRaisesMessage(ValidationError, message):
            campaign.save()
        stored = EmailCampaign.objects.get(pk=self.retry.pk)
        self.assertEqual((stored.manual_emails, stored.audience_type), ("retry-worker@example.com", "manual"))

    def test_a_new_retry_normalizes_its_address(self):
        retry = self.new_retry(manual_emails="  Second@Example.com  ", retry_address="Second@Example.com")
        retry.save()
        stored = EmailCampaign.objects.get(pk=retry.pk)
        self.assertEqual((stored.manual_emails, stored.retry_address), ("second@example.com",) * 2)

    def test_editing_a_retry_drafts_copy_keeps_its_address(self):
        campaign = EmailCampaign.objects.get(pk=self.retry.pk)
        campaign.subject = "Edited subject"
        campaign.save()
        stored = EmailCampaign.objects.get(pk=self.retry.pk)
        self.assertEqual((stored.subject, stored.manual_emails), ("Edited subject", "retry-worker@example.com"))

    def test_a_second_address_is_refused(self):
        self.assert_shape_refused(
            "exactly one email address", manual_emails="retry-worker@example.com\nother@example.com"
        )

    def test_no_address_is_refused(self):
        self.assert_shape_refused("exactly one email address", retry_address="  ")

    def test_an_invalid_address_is_refused(self):
        self.assert_shape_refused("one valid email address", manual_emails="not-an-address", retry_address="x@y")

    def test_a_different_address_is_refused(self):
        self.assert_shape_refused("cannot differ from its retry address", manual_emails="other@example.com")

    def test_another_audience_type_is_refused(self):
        self.assert_shape_refused("must use the Manual Emails audience", audience_type="subscribers")

    def test_an_exclusion_is_refused(self):
        for field, value in (("exclude_audience_type", "subscribers"), ("exclude_ticket_id", "ticket-1")):
            with self.subTest(field=field):
                self.assert_shape_refused("cannot add or exclude another audience", **{field: value})

    def test_a_stored_retrys_audience_is_immutable(self):
        for field, value in (
            ("manual_emails", "other@example.com"),
            ("audience_type", "subscribers"),
            ("exclude_audience_type", "subscribers"),
        ):
            with self.subTest(field=field):
                self.assert_stored_refused("immutable", **{field: value})

    def test_the_reviewed_sending_snapshot_is_immutable(self):
        self.assert_stored_refused("immutable", retry_from_email="someone-else@example.org")

    def test_a_submitted_retry_cannot_return_to_draft(self):
        EmailCampaign.objects.filter(pk=self.retry.pk).update(status="queued")
        self.assert_stored_refused("cannot return to draft", status="draft")

    def test_an_ordinary_campaign_cannot_gain_retry_provenance(self):
        ordinary = EmailCampaign.objects.create(subject="Plain", audience_type="manual", manual_emails="a@example.com")
        ordinary.retry_source_campaign = self.source
        with self.assertRaisesMessage(ValidationError, "cannot gain or lose retry provenance"):
            ordinary.save()
        self.assertIsNone(EmailCampaign.objects.get(pk=ordinary.pk).retry_source_campaign_id)

    def test_a_retry_without_its_snapshot_is_refused_on_create(self):
        with self.assertRaisesMessage(ValidationError, "retain its reviewed sending method"):
            EmailCampaign.objects.create(
                subject="No snapshot",
                audience_type="manual",
                manual_emails="retry-worker@example.com",
                retry_source_campaign=self.source,
                retry_address="retry-worker@example.com",
            )

    def test_a_campaign_whose_row_is_gone_is_checked_on_shape_alone(self):
        # The stored-row comparison has nothing to compare with once the row is gone; the shape rules still apply.
        campaign = EmailCampaign.objects.get(pk=self.retry.pk)
        EmailCampaign.objects.filter(pk=campaign.pk).delete()
        campaign.manual_emails = "other@example.com"
        with self.assertRaisesMessage(ValidationError, "cannot differ from its retry address"):
            campaign._enforce_retry_shape()

    def test_clean_reports_shape_errors_on_the_audience_field(self):
        with self.assertRaises(ValidationError) as ctx:
            self.new_retry(manual_emails="other@example.com").clean()
        self.assertEqual(list(ctx.exception.message_dict), ["manual_emails"])
        self.assertIn("cannot differ from its retry address", ctx.exception.message_dict["manual_emails"][0])


class RetryAudienceMembersTests(TestCase):
    def setUp(self):
        self.retry, _source, _member, _row, _config = make_retry_campaign()
        self.other = make_member(email="extra-member@example.com")

    def test_members_cannot_be_selected_or_excluded_from_either_side(self):
        attempts = (
            ("selected, forward", lambda: self.retry.selected_members.add(self.other)),
            ("excluded, forward", lambda: self.retry.exclude_members.add(self.other)),
            ("selected, reverse", lambda: self.other.selected_campaigns.add(self.retry)),
        )
        for label, attempt in attempts:
            with self.subTest(label), self.assertRaisesMessage(ValidationError, "cannot add selected or excluded"):
                with transaction.atomic():
                    attempt()
        self.assertFalse(self.retry.selected_members.exists())
        self.assertFalse(self.retry.exclude_members.exists())

    def test_an_ordinary_campaign_still_takes_members_from_either_side(self):
        ordinary = EmailCampaign.objects.create(subject="Plain", audience_type="manual", manual_emails="a@example.com")
        ordinary.selected_members.add(self.other)
        self.other.selected_campaigns.add(
            EmailCampaign.objects.create(subject="Two", audience_type="manual", manual_emails="b@example.com")
        )
        ordinary.exclude_members.add(self.other)
        self.assertEqual(self.other.selected_campaigns.count(), 2)
        self.assertTrue(ordinary.exclude_members.filter(pk=self.other.pk).exists())
