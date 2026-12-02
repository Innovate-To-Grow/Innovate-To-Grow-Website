"""A rebuild that downgrades the only trusted permanent report must not leave the campaign hold behind."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.core.models import EmailBounce
from apps.mail.models import BouncedAddress
from apps.mail.services.email_monitoring.addresses import aggregate
from apps.mail.services.email_monitoring.addresses.policies.graph import row_has_graph_hold

from ..helpers import count_now, make_bounce


def _downgrade():
    EmailBounce.objects.update(category="transient", classification="soft")
    return 1


class RebuildForgetsHoldTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_downgraded_report_releases_the_hold(self):
        make_bounce(
            recipient="held@example.org",
            category="hard",
            classification="hard",
            status_code="5.1.1",
            trusted_recipient=True,
            match_method="message_id",
        )
        count_now()
        self.assertTrue(row_has_graph_hold(BouncedAddress.objects.get(address="held@example.org")))
        with patch("apps.mail.services.email_monitoring.addresses.aggregate.links.reclassify_stored", _downgrade):
            aggregate.rebuild()
        count_now()
        row = BouncedAddress.objects.get(address="held@example.org")
        self.assertFalse(row_has_graph_hold(row))

    def test_a_hold_from_a_purged_report_survives(self):
        old = timezone.now() - timezone.timedelta(days=4000)
        BouncedAddress.objects.create(address="old@example.org", trusted_graph_last_permanent_at=old)
        aggregate.rebuild()
        self.assertEqual(BouncedAddress.objects.get(address="old@example.org").trusted_graph_last_permanent_at, old)
