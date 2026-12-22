"""The temporary-failure span on rows counted before it was stored, and on SES logs that bounce again: a new
temporary report never shrinks an old row's span below its earlier temporary failures, and an SES event that is no
longer counted as temporary no longer stretches the span."""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.core.models import EmailBounce
from apps.mail.models import BouncedAddress
from apps.mail.services.email_monitoring.addresses.aggregate.suggestions import suggest, temporary_span
from apps.mail.tests.services.bounced_addresses.helpers import count_now, make_bounce, make_campaign, make_ses_log

Category = EmailBounce.Category
Suggestion = BouncedAddress.Suggestion
ADDRESS = "span-upgrade@example.org"


def _transient(at):
    return make_bounce(
        recipient=ADDRESS,
        classification=EmailBounce.Classification.SOFT,
        category=Category.TRANSIENT,
        status_code="4.4.7",
        diagnostic_code="smtp; 451 4.4.7 temporary failure",
        received_at=at,
    )


def _ses_temporary(at):
    log = make_ses_log(make_campaign(name=f"Blast {at:%H%M%S%f}"), ADDRESS, bounce_type="Transient")
    log.bounce_subtype, log.diagnostic_code, log.bounced_at = "MailboxFull", "smtp; 552 5.2.2 mailbox full", at
    log.save(update_fields=["bounce_subtype", "diagnostic_code", "bounced_at"])
    return log


def _as_before_the_span(**extra):
    """Leave the row as a release before the span was stored left it."""
    BouncedAddress.objects.filter(address=ADDRESS).update(
        first_temporary_failure_at=None, last_temporary_failure_at=None, **extra
    )


class OldRowNewReportTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now = timezone.now()

    def test_a_new_temporary_report_keeps_an_old_rows_repeated_suggestion(self):
        for days in (10, 5, 1):
            _transient(self.now - timedelta(days=days))
        count_now()
        _as_before_the_span()
        self.assertEqual(suggest(BouncedAddress.objects.get(address=ADDRESS)), Suggestion.CONSIDER)

        _transient(self.now - timedelta(minutes=5))
        count_now()

        row = BouncedAddress.objects.get(address=ADDRESS)
        self.assertEqual(row.temporary_total, 4)
        self.assertEqual(row.first_temporary_failure_at, self.now - timedelta(days=10))
        self.assertEqual(row.last_temporary_failure_at, self.now - timedelta(minutes=5))
        self.assertEqual(row.suggestion, Suggestion.CONSIDER)

    def test_an_old_ses_recount_uses_the_ses_span_until_recounted(self):
        _ses_temporary(self.now - timedelta(days=9))
        _transient(self.now - timedelta(minutes=1))
        _transient(self.now)
        count_now()
        row = BouncedAddress.objects.get(address=ADDRESS)
        old_ses = {key: value for key, value in row.ses_last.items() if not key.startswith("temporary_")}
        _as_before_the_span(ses_last=old_ses)

        row = BouncedAddress.objects.get(address=ADDRESS)
        self.assertEqual(temporary_span(row), (self.now - timedelta(days=9), self.now))
        self.assertEqual(suggest(row), Suggestion.CONSIDER)


class SesRebounceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now = timezone.now()

    def test_an_ses_log_that_bounces_again_as_vacation_leaves_the_span(self):
        log = _ses_temporary(self.now - timedelta(days=9))
        count_now()
        log.bounce_subtype = "General"
        log.diagnostic_code = "smtp; 250 2.0.0 auto-reply: out of office on vacation"
        log.bounced_at = self.now - timedelta(minutes=30)
        log.save(update_fields=["bounce_subtype", "diagnostic_code", "bounced_at", "updated_at"])
        for minutes in (20, 10, 1):
            _transient(self.now - timedelta(minutes=minutes))

        count_now()

        row = BouncedAddress.objects.get(address=ADDRESS)
        self.assertEqual(row.ses_last["review_counts"], {"vacation": 1})
        self.assertEqual(row.temporary_total, 3)
        self.assertEqual(temporary_span(row), (self.now - timedelta(minutes=20), self.now - timedelta(minutes=1)))
        self.assertNotEqual(row.suggestion, Suggestion.CONSIDER)

    def test_an_ses_log_that_bounces_again_as_permanent_leaves_the_span(self):
        log = _ses_temporary(self.now - timedelta(days=9))
        _transient(self.now)
        count_now()
        log.bounce_type, log.bounce_subtype, log.bounced_at = "Permanent", "General", self.now - timedelta(minutes=2)
        log.save(update_fields=["bounce_type", "bounce_subtype", "bounced_at", "updated_at"])

        count_now()

        row = BouncedAddress.objects.get(address=ADDRESS)
        self.assertEqual(row.temporary_total, 1)
        self.assertEqual(temporary_span(row), (self.now, self.now))
