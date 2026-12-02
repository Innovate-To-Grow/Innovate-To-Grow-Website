"""Send As isolation is for admin-inbox replies only. Notification Delivery, campaign and bulk mail whose From Email is
another scoped mailbox than the Sender Mailbox still need Send As; Exchange refusing it opens the PERMISSION breaker on
the first message, so the queued rest waits for the grant instead of each failing for good.
"""

from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase

from apps.core.models import DeliveryRateState, EmailServiceConfig
from apps.core.services import delivery_rates as rates
from apps.core.services.email import PermanentEmailDeliveryError, deliver_email, resolve_provider
from apps.core.services.email.sending.exceptions import EmailRateDeferred
from apps.core.tests.services.delivery_rates.email.test_graph_rate_control import RESOLVE, GraphTrafficMixin
from apps.core.tests.services.delivery_rates.helpers import FakeClock
from apps.core.tests.services.graph.provider.test_email_graph import (
    MAILBOX,
    GraphFixtureMixin,
    error_body,
    graph_response,
    make_provider,
    simple_message,
)
from apps.core.tests.services.graph.transport.test_email_graph_registry import create_graph_config

OTHER_MAILBOX = "i2g@contoso.com"


def _factory(config, **options):
    del options
    return make_provider(from_email=config.from_email, isolate_send_as=getattr(config, "isolate_send_as", False))


class NotificationSendAsRefusalTests(GraphTrafficMixin, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.clock = FakeClock().install(self)
        patcher = patch(RESOLVE, side_effect=_factory)
        patcher.start()
        self.addCleanup(patcher.stop)

    def send(self):
        # Notification Delivery itself: From Email is a scoped mailbox other than the Sender Mailbox.
        config = EmailServiceConfig(name="Mail", is_active=True, provider="graph", from_email=OTHER_MAILBOX)
        return deliver_email(simple_message(), config=config)

    def test_a_missing_send_as_grant_pauses_graph_mail_instead_of_failing_each_message(self):
        denied = graph_response(403, body=error_body("ErrorSendAsDenied"))
        self.script(send=[denied] * 5)

        with self.assertLogs("apps.core.services.email.graph.provider", level="WARNING"):
            with self.assertRaises(PermanentEmailDeliveryError):
                self.send()
        for _ in range(4):
            with self.assertRaises(EmailRateDeferred):
                self.send()

        self.assertEqual(len(self.fake.send_requests), 1)
        self.assertEqual(len(self.fake.token_requests), 1)
        state = DeliveryRateState.objects.get(channel="graph_send", identity=MAILBOX)
        self.assertEqual(state.breaker_reason, rates.Reason.PERMISSION)


class FactoryIsolationFlagTests(GraphFixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        create_graph_config(mailbox="shared@contoso.com")

    def config(self, **extra):
        return SimpleNamespace(provider="graph", from_email="noreply@ucmerced.edu", from_name="I2G", **extra)

    def test_a_plain_delivery_configuration_keeps_the_breaker(self):
        self.assertFalse(resolve_provider(self.config()).isolate_send_as)

    def test_a_reply_stand_in_asks_for_isolation(self):
        self.assertTrue(resolve_provider(self.config(isolate_send_as=True)).isolate_send_as)
