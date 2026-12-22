"""``inline_batch_limit``: how many messages one request may send inline at the family's current rate, from the
policy and the identity's Smart state; nothing for a family with no resolver or no active channel."""

from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase

from apps.core.models import DeliveryRateState
from apps.core.services import delivery_rates as rates
from apps.core.services.delivery_rates.lifecycle import families

from ..helpers import Channel, FakeClock, set_policy

MAILBOX = "i2g@example.edu"
GRAPH = rates.Target(Channel.GRAPH_SEND, MAILBOX)


class InlineBatchLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.clock = FakeClock().install(self)

    def test_a_family_without_a_resolver_has_no_target_or_limit(self):
        self.assertIsNone(rates.active_target(rates.Family.INBOX))
        self.assertIsNone(rates.inline_batch_limit(rates.Family.INBOX))

    def test_the_manual_rate_sets_the_batch_before_any_state_exists(self):
        set_policy(Channel.GRAPH_SEND, smart_enabled=False, manual_rate=Decimal(12))  # one per 5 s
        with patch.object(families, "active_target", return_value=GRAPH):
            limit = rates.inline_batch_limit(rates.Family.EMAIL)

        # The 3-message burst, then 0.2 a second for the 25 s inline budget.
        self.assertEqual(limit, 8)
        self.assertFalse(DeliveryRateState.objects.exists())

    def test_a_smart_cut_shrinks_the_batch(self):
        with patch.object(families, "active_target", return_value=GRAPH):
            before = rates.inline_batch_limit(rates.Family.EMAIL)
            rates.record(rates.admit(Channel.GRAPH_SEND, MAILBOX), rates.throttle(retry_after=1))
            after = rates.inline_batch_limit(rates.Family.EMAIL)

        self.assertLess(after, before)
        self.assertGreaterEqual(after, 1)
