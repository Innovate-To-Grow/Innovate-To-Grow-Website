"""How an AWS send failure is classified for retry safety: transient (never accepted), permanent (rejected), or
uncertain (the request may have been processed) — and the message never carries provider details."""

from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    ConnectionClosedError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ParamValidationError,
    ReadTimeoutError,
)
from django.test import SimpleTestCase

from apps.core.services.aws.provider_outcomes import (
    PROVIDER_OUTCOME_PERMANENT,
    PROVIDER_OUTCOME_TRANSIENT,
    PROVIDER_OUTCOME_UNCERTAIN,
    classify_aws_send_failure,
)


def client_error(code, status=400):
    return ClientError(
        {"Error": {"Code": code, "Message": "secret detail"}, "ResponseMetadata": {"HTTPStatusCode": status}},
        "SendEmail",
    )


class ClassifyAwsSendFailureTests(SimpleTestCase):
    def outcome(self, exc):
        return classify_aws_send_failure(exc, provider="SES")

    def test_throttles_and_server_errors_are_transient(self):
        for exc in (client_error("Throttling"), client_error("Odd", 429), client_error("Odd", 503)):
            with self.subTest(exc=exc):
                self.assertEqual(
                    self.outcome(exc), (PROVIDER_OUTCOME_TRANSIENT, "SES temporarily rejected the request.")
                )

    def test_other_client_errors_are_permanent_and_leak_nothing(self):
        outcome, message = self.outcome(client_error("MessageRejected"))
        self.assertEqual(outcome, PROVIDER_OUTCOME_PERMANENT)
        self.assertNotIn("secret detail", message)
        self.assertEqual(self.outcome(ClientError({}, "SendEmail"))[0], PROVIDER_OUTCOME_PERMANENT)

    def test_connect_failures_happen_before_acceptance(self):
        for exc in (EndpointConnectionError(endpoint_url="https://x"), ConnectTimeoutError(endpoint_url="https://x")):
            with self.subTest(exc=type(exc).__name__):
                self.assertEqual(self.outcome(exc)[0], PROVIDER_OUTCOME_TRANSIENT)

    def test_a_request_that_fails_validation_is_permanent(self):
        exc = ParamValidationError(report="missing Destination")
        self.assertEqual(self.outcome(exc), (PROVIDER_OUTCOME_PERMANENT, "SES request validation failed."))

    def test_a_lost_response_is_uncertain(self):
        for exc in (ReadTimeoutError(endpoint_url="https://x"), ConnectionClosedError(endpoint_url="https://x")):
            with self.subTest(exc=type(exc).__name__):
                self.assertEqual(
                    self.outcome(exc), (PROVIDER_OUTCOME_UNCERTAIN, "SES response was lost after the request began.")
                )

    def test_any_other_failure_is_uncertain(self):
        for exc in (BotoCoreError(), RuntimeError("boom")):
            with self.subTest(exc=type(exc).__name__):
                self.assertEqual(
                    self.outcome(exc), (PROVIDER_OUTCOME_UNCERTAIN, "SES request outcome could not be confirmed.")
                )
