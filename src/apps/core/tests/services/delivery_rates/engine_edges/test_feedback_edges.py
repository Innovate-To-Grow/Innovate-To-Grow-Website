"""Feedback edge cases: answers for a state row that is gone, a shorter throttle inside a longer cooldown, the
discovery refresh hint, the bulk-lane release, ``held_for`` and a per-identity Smart reset."""

from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase

from apps.core.models import DeliveryRateState
from apps.core.services import delivery_rates as rates

from ..helpers import START, Channel, FakeClock, set_policy

MAILBOX = "i2g@example.edu"
OTHER = "other@example.edu"
SES = "7:us-west-2"


def state_of(channel=Channel.GRAPH_SEND, identity=MAILBOX):
    return DeliveryRateState.objects.get(channel=channel, identity=identity)


class FeedbackEdgeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.clock = FakeClock().install(self)

    def test_an_answer_for_a_deleted_state_row_is_dropped(self):
        recorded, released = rates.admit(Channel.GRAPH_SEND, MAILBOX), rates.admit(Channel.GRAPH_SEND, MAILBOX)
        DeliveryRateState.objects.all().delete()

        rates.record(recorded, rates.throttle(retry_after=60))
        rates.release(released)

        self.assertTrue(recorded.settled and released.settled)
        self.assertFalse(DeliveryRateState.objects.exists())
        self.assertIsNone(rates.held_for(recorded))

    def test_a_shorter_throttle_keeps_the_longer_cooldown_and_an_uncertain_one_freezes_the_factor(self):
        first, second = rates.admit(Channel.GRAPH_SEND, MAILBOX), rates.admit(Channel.GRAPH_SEND, MAILBOX)
        rates.record(first, rates.throttle(retry_after=600))
        cut = state_of()
        self.clock.advance(5)

        rates.record(second, rates.throttle(retry_after=1, uncertain=True))

        state = state_of()
        self.assertEqual(state.cooldown_until, cut.cooldown_until)
        self.assertEqual(state.consecutive_throttles, 2)
        # Same throttle episode: no second cut, but the recovery clock restarts (freeze).
        self.assertEqual(state.factor_base, cut.factor_base)
        self.assertEqual(state.last_cut_at, cut.last_cut_at)
        self.assertEqual(state.factor_changed_at, START + timedelta(seconds=5))

    def test_a_throttle_never_postpones_a_discovery_refresh_that_is_already_due_sooner(self):
        admission = rates.admit(Channel.SES_SEND, SES)
        soon = START + timedelta(seconds=10)
        DeliveryRateState.objects.filter(pk=admission.state_id).update(discovered_at=START, discovery_next_at=soon)

        rates.record(admission, rates.throttle(retry_after=5))

        self.assertEqual(state_of(Channel.SES_SEND, SES).discovery_next_at, soon)

    def test_a_throttle_pulls_a_later_discovery_refresh_forward_to_the_refresh_gap(self):
        admission = rates.admit(Channel.SES_SEND, SES)
        later = START + timedelta(hours=6)
        DeliveryRateState.objects.filter(pk=admission.state_id).update(discovered_at=START, discovery_next_at=later)

        rates.record(admission, rates.throttle(retry_after=5))

        self.assertEqual(state_of(Channel.SES_SEND, SES).discovery_next_at, START + timedelta(seconds=60))

    def test_releasing_the_latest_bulk_admission_gives_back_its_bulk_slot(self):
        set_policy(Channel.GRAPH_SEND, smart_enabled=False, manual_rate=Decimal(30))
        with rates.wait_mode(rates.WaitMode.DEDICATED):
            rates.admit(Channel.GRAPH_SEND, MAILBOX, lane=rates.Lane.BULK)
            before = state_of()
            latest = rates.admit(Channel.GRAPH_SEND, MAILBOX, lane=rates.Lane.BULK)
        self.assertNotEqual(state_of().tat_bulk, before.tat_bulk)

        rates.release(latest)

        state = state_of()
        self.assertEqual((state.tat, state.tat_bulk), (before.tat, before.tat_bulk))

    def test_held_for_counts_whole_seconds_until_the_cooldown_ends_then_nothing(self):
        admission = rates.admit(Channel.GRAPH_SEND, MAILBOX)
        rates.record(admission, rates.throttle(retry_after=30))

        self.clock.advance(10.5)
        self.assertEqual(rates.held_for(admission), 20)
        self.clock.advance(19)  # 0.5 s left still counts as one whole second
        self.assertEqual(rates.held_for(admission), 1)
        self.clock.advance(1)
        self.assertIsNone(rates.held_for(admission))

    def test_reset_smart_for_one_identity_leaves_the_others_alone(self):
        for identity in (MAILBOX, OTHER):
            rates.record(rates.admit(Channel.GRAPH_SEND, identity), rates.throttle(retry_after=1))
        self.clock.advance(2)

        self.assertEqual(rates.reset_smart(Channel.GRAPH_SEND, MAILBOX), 1)

        self.assertEqual((state_of().mode, state_of().consecutive_throttles), ("", 0))
        other = state_of(identity=OTHER)
        self.assertEqual((other.mode, other.consecutive_throttles), (DeliveryRateState.Mode.SMART, 1))
