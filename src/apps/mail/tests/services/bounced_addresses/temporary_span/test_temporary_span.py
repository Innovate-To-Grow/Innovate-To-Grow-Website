"""The "Repeated temporary failures" suggestion measures the span of the temporary failures only (finding s07-05):
an unrelated older report of another kind never makes a burst of temporary failures look repeated over days."""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.core.models import EmailBounce
from apps.mail.models import BouncedAddress
from apps.mail.services.email_monitoring.addresses import aggregate
from apps.mail.services.email_monitoring.addresses.aggregate.suggestions import temporary_span
from apps.mail.tests.services.bounced_addresses.helpers import (
    count_now,
    make_bounce,
    make_campaign,
    make_row,
    make_ses_log,
)

Category = EmailBounce.Category
Classification = EmailBounce.Classification
Suggestion = BouncedAddress.Suggestion
ADDRESS = "span@example.org"


# Status codes the current rules classify as each category, so a rebuild classifies the reports the same way.
CODES = {
    Category.TRANSIENT: ("4.4.7", "smtp; 451 4.4.7 temporary failure"),
    Category.MAILBOX_FULL: ("4.2.2", "smtp; 452 4.2.2 mailbox full"),
    Category.POLICY_REJECTED: ("5.7.1", "smtp; 550 5.7.1 rejected by recipient policy"),
}


def _report(category, at, classification=Classification.SOFT):
    code, diagnostic = CODES[category]
    return make_bounce(
        recipient=ADDRESS,
        classification=classification,
        category=category,
        status_code=code,
        diagnostic_code=diagnostic,
        received_at=at,
    )


def _ses_temporary(at):
    """An SES event for a full mailbox (a review-counted temporary failure)."""
    log = make_ses_log(make_campaign(name=f"Blast {at:%H%M%S%f}"), ADDRESS, bounce_type="Transient")
    log.bounce_subtype = "MailboxFull"
    log.bounced_at = at
    log.save(update_fields=["bounce_subtype", "bounced_at"])
    return log


class TemporarySpanTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now = timezone.now()

    def _row(self):
        return BouncedAddress.objects.get(address=ADDRESS)

    def test_an_old_policy_report_does_not_stretch_a_burst_of_temporary_failures(self):
        _report(Category.POLICY_REJECTED, self.now - timedelta(days=19), Classification.REJECTED)
        burst = [self.now - timedelta(minutes=minutes) for minutes in (30, 20, 10)]
        for at in burst:
            _report(Category.TRANSIENT, at)

        count_now()

        row = self._row()
        self.assertEqual((row.first_temporary_failure_at, row.last_temporary_failure_at), (burst[0], burst[-1]))
        self.assertEqual(row.first_bounce_at, self.now - timedelta(days=19))
        self.assertEqual(row.suggestion, Suggestion.POLICY)

    def test_temporary_failures_over_a_week_still_suggest_considering_the_address(self):
        _report(Category.MAILBOX_FULL, self.now - timedelta(days=8))
        _report(Category.TRANSIENT, self.now - timedelta(hours=1))
        _report(Category.TRANSIENT, self.now)

        count_now()

        row = self._row()
        self.assertEqual(row.first_temporary_failure_at, self.now - timedelta(days=8))
        self.assertEqual(row.suggestion, Suggestion.CONSIDER)

    def test_ses_temporary_events_and_graph_reports_share_one_span(self):
        _ses_temporary(self.now - timedelta(days=9))
        _report(Category.POLICY_REJECTED, self.now - timedelta(days=20), Classification.REJECTED)
        _report(Category.TRANSIENT, self.now - timedelta(minutes=5))
        _report(Category.MAILBOX_FULL, self.now)

        count_now()

        row = self._row()
        self.assertEqual(temporary_span(row), (self.now - timedelta(days=9), self.now))
        self.assertEqual(row.suggestion, Suggestion.CONSIDER)

    def test_a_graph_restart_keeps_the_ses_temporary_dates(self):
        _ses_temporary(self.now - timedelta(days=9))
        _report(Category.TRANSIENT, self.now)
        count_now()

        aggregate.park_graph()
        count_now()

        row = self._row()
        self.assertEqual((row.first_temporary_failure_at, row.last_temporary_failure_at), (self.now, self.now))
        self.assertEqual(temporary_span(row), (self.now - timedelta(days=9), self.now))


class OldRowTests(TestCase):
    """Rows counted before the span was stored: the old Graph span until a new temporary report seeds it."""

    def setUp(self):
        cache.clear()
        self.now = timezone.now()

    def test_an_old_row_keeps_its_old_graph_span(self):
        old = self.now - timedelta(days=19)
        row = make_row(
            ADDRESS,
            hard_count=0,
            rejected_count=1,
            soft_count=3,
            category_counts={"policy_rejected": 1, "transient": 3},
            first_bounce_at=old,
            graph_first_at=old,
        )
        self.assertIsNone(row.first_temporary_failure_at)
        self.assertEqual(row.suggestion, Suggestion.CONSIDER)

    def test_rebuild_counts_backfills_the_span_from_the_stored_reports(self):
        old = self.now - timedelta(days=19)
        _report(Category.POLICY_REJECTED, old, Classification.REJECTED)
        burst = [self.now - timedelta(minutes=minutes) for minutes in (30, 20, 10)]
        for at in burst:
            _report(Category.TRANSIENT, at)
        count_now()
        # As a release before the span was stored left the row.
        BouncedAddress.objects.filter(address=ADDRESS).update(
            first_temporary_failure_at=None, last_temporary_failure_at=None, suggestion=Suggestion.CONSIDER
        )

        aggregate.rebuild()
        count_now()

        row = BouncedAddress.objects.get(address=ADDRESS)
        self.assertEqual((row.first_temporary_failure_at, row.last_temporary_failure_at), (burst[0], burst[-1]))
        self.assertEqual(row.suggestion, Suggestion.POLICY)
