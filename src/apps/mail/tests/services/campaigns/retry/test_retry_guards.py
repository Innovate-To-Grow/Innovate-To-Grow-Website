"""The send-time rechecks of a retry: its recipient log, the resolved audience, and an earlier successful retry."""

from django.test import TestCase

from apps.event.tests.helpers import make_member
from apps.mail.models import EmailCampaign, RecipientLog
from apps.mail.services.campaign.content.retry import (
    RetryRefused,
    assert_retry_campaign_eligible,
    assert_retry_recipients,
    retry_address_for,
)
from apps.mail.tests.services.campaigns.retry.helpers import make_retry_campaign

ADDRESS = "retry-worker@example.com"


class RetryRecipientLogGuardTests(TestCase):
    def setUp(self):
        self.retry, self.source, self.member, _row, self.config = make_retry_campaign()
        EmailCampaign.objects.filter(pk=self.retry.pk).update(status="sending")
        self.retry.refresh_from_db()

    def log(self, **fields):
        return RecipientLog.objects.create(
            campaign=self.retry, **{"member": self.member, "email_address": ADDRESS, "status": "queued", **fields}
        )

    def test_the_one_matching_log_passes(self):
        log = self.log(email_address="Retry-Worker@Example.com")
        eligibility = assert_retry_campaign_eligible(self.retry, recipient_log=log)
        self.assertEqual((eligibility.address, eligibility.member_id), (ADDRESS, self.member.pk))

    def test_a_second_log_is_refused(self):
        log = self.log()
        self.log(email_address="other@example.com")
        with self.assertRaisesMessage(RetryRefused, "exactly one recipient log"):
            assert_retry_campaign_eligible(self.retry, recipient_log=log)

    def test_a_log_for_another_address_is_refused(self):
        log = self.log(email_address="other@example.com")
        with self.assertRaisesMessage(RetryRefused, "no longer matches its locked address"):
            assert_retry_campaign_eligible(self.retry, recipient_log=log)

    def test_a_log_for_another_member_is_refused(self):
        log = self.log(member=make_member(email="someone-else@example.com"))
        with self.assertRaisesMessage(RetryRefused, "no longer linked to the eligible contact"):
            assert_retry_campaign_eligible(self.retry, recipient_log=log)

    def test_the_retrys_own_delivered_log_is_not_an_earlier_success(self):
        # A sibling retry for the same source/address cannot exist (unique constraint), so the "already retried
        # successfully" check excludes the campaign itself: its own delivered log must not refuse it.
        RecipientLog.objects.create(campaign=self.retry, member=self.member, email_address=ADDRESS, status="delivered")
        self.assertIsNotNone(assert_retry_campaign_eligible(self.retry))

    def test_an_ordinary_campaign_has_no_retry_eligibility(self):
        ordinary = EmailCampaign.objects.create(subject="Plain", audience_type="manual", manual_emails=ADDRESS)
        self.assertIsNone(assert_retry_campaign_eligible(ordinary))

    def test_selected_members_added_behind_the_guard_are_refused(self):
        through = EmailCampaign.selected_members.through
        through.objects.bulk_create([through(emailcampaign_id=self.retry.pk, member_id=self.member.pk)])
        with self.assertRaisesMessage(RetryRefused, "cannot contain selected or excluded members"):
            assert_retry_campaign_eligible(self.retry)

    def test_a_retry_whose_audience_was_rewritten_is_refused(self):
        self.retry.manual_emails = "other@example.com"
        with self.assertRaisesMessage(RetryRefused, "no longer matches its locked address"):
            assert_retry_campaign_eligible(self.retry)


class RetryResolvedRecipientsTests(TestCase):
    def setUp(self):
        self.retry, _source, self.member, _row, _config = make_retry_campaign()

    def test_the_eligible_linked_contact_passes(self):
        assert_retry_recipients(self.retry, [{"email": "Retry-Worker@Example.com", "member_id": self.member.pk}])

    def test_any_other_resolution_is_refused(self):
        other = make_member(email="other-resolved@example.com")
        cases = (
            ([], "exactly one recipient"),
            ([{"email": ADDRESS, "member_id": self.member.pk}] * 2, "exactly one recipient"),
            ([{"email": "other-resolved@example.com", "member_id": self.member.pk}], "does not match its locked"),
            ([{"email": ADDRESS, "member_id": other.pk}], "no longer the eligible linked contact"),
        )
        for recipients, message in cases:
            with self.subTest(message=message, count=len(recipients)):
                with self.assertRaisesMessage(RetryRefused, message):
                    assert_retry_recipients(self.retry, recipients)

    def test_an_ordinary_campaign_is_not_checked(self):
        ordinary = EmailCampaign.objects.create(subject="Plain", audience_type="manual", manual_emails=ADDRESS)
        self.assertIsNone(assert_retry_recipients(ordinary, []))


class RetryAddressOfferTests(TestCase):
    def setUp(self):
        self.retry, self.source, self.member, _row, _config = make_retry_campaign()

    def test_only_a_currently_eligible_address_is_offered(self):
        self.assertEqual(retry_address_for(self.source, " Retry-Worker@Example.com "), ADDRESS)
        self.assertEqual(retry_address_for(self.source, ""), "")
        self.assertEqual(retry_address_for(self.source, "x" * 250 + "@example.com"), "")

    def test_a_deactivated_member_is_not_offered(self):
        type(self.member).objects.filter(pk=self.member.pk).update(is_active=False)
        self.assertEqual(retry_address_for(self.source, ADDRESS), "")
