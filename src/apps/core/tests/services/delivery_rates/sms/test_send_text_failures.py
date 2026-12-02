"""SMS send failures without an AWS answer, and bookkeeping failures that must never change a message's outcome."""

from unittest.mock import patch

from botocore.exceptions import EndpointConnectionError, ReadTimeoutError
from django.test import TestCase

from apps.core.models import AWSCredentialConfig, DeliveryUsageBucket
from apps.core.services import delivery_rates as rates
from apps.core.services.aws import sms_send
from apps.core.tests.services.delivery_rates.sms import test_send_text_message as base
from apps.core.tests.services.delivery_rates.sms.test_sms_rate_control import NUMBER, REGION, add_error

DESTINATION = "+12095550101"


class SendTextFailureTests(TestCase):
    # The fixture of SendTextMessageTests (an SMS config and a stubbed client), without re-running its tests.
    setUp = base.SendTextMessageTests.setUp
    state = base.SendTextMessageTests.state
    expect_send = base.SendTextMessageTests.expect_send

    def _failing_call(self, exc):
        return patch.object(self.client, "send_text_message", side_effect=exc)

    def test_an_unreachable_endpoint_is_transient_and_gives_the_daily_usage_back(self):
        with (
            self._failing_call(EndpointConnectionError(endpoint_url="https://x")),
            self.assertRaises(sms_send.SmsDeliveryError) as caught,
        ):
            sms_send.send_text_message(DESTINATION, "Hello")

        self.assertEqual((caught.exception.outcome, caught.exception.code), ("transient", ""))
        state = self.state()
        self.assertEqual(state.last_signal, rates.SignalKind.NONE)
        self.assertFalse(DeliveryUsageBucket.objects.filter(state=state, total__gt=0).exists())

    def test_a_lost_response_is_uncertain_and_keeps_the_slot(self):
        with (
            self._failing_call(ReadTimeoutError(endpoint_url="https://x")),
            self.assertRaises(sms_send.SmsDeliveryError) as caught,
        ):
            sms_send.send_text_message(DESTINATION, "Hello")

        self.assertEqual(caught.exception.outcome, "uncertain")
        state = self.state()
        self.assertEqual(state.last_signal, rates.SignalKind.UNCERTAIN)
        self.assertTrue(DeliveryUsageBucket.objects.filter(state=state, total=1).exists())

    def test_a_failure_to_record_the_outcome_is_logged_not_raised(self):
        self.expect_send()

        with (
            patch.object(sms_send, "record", side_effect=RuntimeError("db gone")),
            self.assertLogs(sms_send.logger, "ERROR") as logs,
        ):
            self.assertEqual(sms_send.send_text_message(DESTINATION, "Hello"), "sms-1")

        self.assertIn("Could not record the delivery-rate outcome", logs.output[0])

    def test_a_failure_to_read_the_hold_only_drops_the_wait_hint(self):
        add_error(self.stubber, "ThrottlingException")

        with (
            patch.object(sms_send, "held_for", side_effect=RuntimeError("db gone")),
            self.assertLogs(sms_send.logger, "ERROR"),
            self.assertRaises(sms_send.SmsDeliveryError) as caught,
        ):
            sms_send.send_text_message(DESTINATION, "Hello")

        self.assertEqual((caught.exception.outcome, caught.exception.retry_after), ("transient", None))

    def test_resolve_sender_uses_a_given_config_and_refuses_one_without_a_number(self):
        config = AWSCredentialConfig.load()
        self.assertEqual(sms_send.resolve_sender(config), sms_send.SmsSender(REGION, NUMBER))

        with (
            patch.object(AWSCredentialConfig, "resolved_sms_from_number", return_value=""),
            self.assertRaises(sms_send.SmsDeliveryError) as caught,
        ):
            sms_send.resolve_sender(config)
        self.assertEqual((str(caught.exception), caught.exception.outcome), (sms_send.NOT_CONFIGURED, "permanent"))
