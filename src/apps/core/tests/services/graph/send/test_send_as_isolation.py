"""Send As isolation: an admin-inbox reply From another mailbox goes out through the Sender Mailbox, which needs an Exchange "Send
As" grant on that mailbox. Exchange refusing it (403 ``ErrorSendAsDenied``) fails that one message for good and
leaves the Sender Mailbox's permission breaker closed; the same refusal for the Sender Mailbox itself still opens it.
"""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase

from apps.core.models import DeliveryRateState, EmailServiceConfig
from apps.core.services import delivery_rates as rates
from apps.core.services.email import PermanentEmailDeliveryError, TransientEmailDeliveryError, deliver_email
from apps.core.services.email.graph.transport import HttpResponse
from apps.core.services.email.graph.transport.errors import send_mail_error
from apps.core.services.email.sending.exceptions import EmailRateDeferred
from apps.core.tests.services.delivery_rates.email.test_graph_rate_control import RESOLVE, GraphTrafficMixin
from apps.core.tests.services.delivery_rates.helpers import FakeClock
from apps.core.tests.services.graph.provider.test_email_graph import (
    MAILBOX,
    error_body,
    graph_response,
    make_provider,
    simple_message,
)

OTHER_MAILBOX = "i2g@contoso.com"


class SendAsRefusalTests(GraphTrafficMixin, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.clock = FakeClock().install(self)
        patcher = patch(
            RESOLVE,
            side_effect=lambda config, **options: make_provider(
                from_email=config.from_email, isolate_send_as=getattr(config, "isolate_send_as", False)
            ),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def send(self, from_email):
        config = EmailServiceConfig(name="Mail", is_active=True, provider="graph", from_email=from_email)
        config.isolate_send_as = True  # what the admin inbox's reply stand-in carries (SendIdentity.delivery_config)
        return deliver_email(simple_message(), config=config)

    def state(self):
        return DeliveryRateState.objects.get(channel="graph_send", identity=MAILBOX)

    def test_send_as_denied_for_another_mailbox_fails_only_that_message(self):
        self.script(send=[graph_response(403, body=error_body("ErrorSendAsDenied")), graph_response(202)])

        with self.assertLogs("apps.core.services.email.graph.provider", level="WARNING"):
            with self.assertRaises(PermanentEmailDeliveryError) as caught:
                self.send(OTHER_MAILBOX)

        error = caught.exception
        self.assertNotIsInstance(error, TransientEmailDeliveryError)
        self.assertIn("Send As", str(error))
        self.assertIn("(ErrorSendAsDenied)", str(error))
        self.assertEqual(error.rate_signal.kind, rates.SignalKind.NONE)
        self.assertEqual(self.state().breaker_state, DeliveryRateState.BreakerState.CLOSED)

        self.send(MAILBOX)  # the Sender Mailbox's own mail still goes out
        self.assertEqual(len(self.fake.send_requests), 2)
        self.assertEqual(self.state().breaker_state, DeliveryRateState.BreakerState.CLOSED)

    def test_inner_error_code_and_case_of_the_from_address_are_recognised(self):
        body = b'{"error": {"code": "ErrorAccessDenied", "innerError": {"code": "ErrorSendAsDenied"}}}'
        self.script(send=[graph_response(403, body=body), graph_response(202)])

        with self.assertLogs("apps.core.services.email.graph.provider", level="WARNING"):
            with self.assertRaises(PermanentEmailDeliveryError) as caught:
                self.send(OTHER_MAILBOX.upper())

        self.assertEqual(caught.exception.rate_signal.kind, rates.SignalKind.NONE)
        self.send(MAILBOX)

    def test_send_as_denied_for_the_sender_mailbox_itself_still_opens_the_permission_breaker(self):
        self.script(send=graph_response(403, body=error_body("ErrorSendAsDenied")))

        with self.assertLogs("apps.core.services.email.graph.provider", level="WARNING"):
            with self.assertRaises(PermanentEmailDeliveryError):
                self.send(MAILBOX.upper())

        self.assertEqual(self.state().breaker_reason, rates.Reason.PERMISSION)
        with self.assertRaises(EmailRateDeferred):
            self.send(MAILBOX)

    def test_other_permission_failures_for_another_mailbox_still_open_the_breaker(self):
        self.script(send=graph_response(403, body=error_body("ErrorAccessDenied")))

        with self.assertLogs("apps.core.services.email.graph.provider", level="WARNING"):
            with self.assertRaises(PermanentEmailDeliveryError):
                self.send(OTHER_MAILBOX)

        self.assertEqual(self.state().breaker_reason, rates.Reason.PERMISSION)


class SendMailErrorTests(TestCase):
    def test_send_as_refusal_is_only_isolated_when_the_from_address_is_another_mailbox(self):
        response = HttpResponse(403, {}, error_body("ErrorSendAsDenied"))

        isolated = send_mail_error(response, send_as_other=True)
        breaker = send_mail_error(response)

        self.assertIsInstance(isolated, PermanentEmailDeliveryError)
        self.assertEqual(isolated.rate_signal.kind, rates.SignalKind.NONE)
        self.assertEqual((breaker.rate_signal.kind, breaker.rate_signal.reason), ("blocked", rates.Reason.PERMISSION))

    def test_a_404_for_another_mailbox_is_not_a_send_as_refusal(self):
        error = send_mail_error(HttpResponse(404, {}, error_body("ErrorSendAsDenied")), send_as_other=True)

        self.assertEqual(error.rate_signal.reason, rates.Reason.PERMISSION)
