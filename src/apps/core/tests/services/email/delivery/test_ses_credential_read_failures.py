"""SES credentials that Secrets Manager could not hand out right now are a Transient failure, not a Permanent one.

Every error reading the credential secret used to become "AWS SES credentials are not configured." (Permanent), so
during a Secrets Manager blip each campaign recipient processed was marked failed for good and each sign-in code
email failed outright, although nothing had been sent.
"""

import json
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError, EndpointConnectionError, ReadTimeoutError
from django.core.cache import cache
from django.test import TestCase

from apps.core.models import AWSCredentialConfig, EmailServiceConfig
from apps.core.services.aws import secret_store
from apps.core.services.aws.credentials import resolve_aws_credentials
from apps.core.services.delivery_rates.rules.signals import SignalKind
from apps.core.services.email import (
    EmailMessage,
    PermanentEmailDeliveryError,
    TransientEmailDeliveryError,
    deliver_email,
)
from apps.core.services.email.ses import SESProvider

ARN = "arn:aws:secretsmanager:us-west-2:394167325273:secret:itg/backend/aws-credentials/test-AbCdEf"
MESSAGE = EmailMessage(subject="Your code", to=("pat@example.com",), html_body="<p>123456</p>")


def client_error(code, status):
    return ClientError({"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}, "GetSecretValue")


class SesCredentialReadFailureTests(TestCase):
    def setUp(self):
        cache.clear()
        secret_store._read_credentials.cache_clear()
        self.addCleanup(secret_store._read_credentials.cache_clear)
        EmailServiceConfig.objects.create(name="Mail", is_active=True, from_email="noreply@example.org")
        AWSCredentialConfig.objects.create(
            name="AWS", is_active=True, credentials_secret_arn=ARN, default_region="us-west-2"
        )

    def secret_read(self, **behaviour):
        secrets = MagicMock()
        secrets.get_secret_value.configure_mock(**behaviour)
        return patch.object(secret_store.boto3, "client", return_value=secrets)

    def test_an_unreachable_or_busy_secrets_manager_is_transient_and_pauses_ses(self):
        failures = {
            "unreachable": EndpointConnectionError(endpoint_url="https://secretsmanager.us-west-2.amazonaws.com/"),
            "timed out": ReadTimeoutError(endpoint_url="https://secretsmanager.us-west-2.amazonaws.com/"),
            "throttled": client_error("ThrottlingException", 400),
            "internal error": client_error("InternalServiceError", 500),
        }
        for label, failure in failures.items():
            secret_store._read_credentials.cache_clear()
            with self.subTest(label), self.secret_read(side_effect=failure) as clients:
                with self.assertRaises(TransientEmailDeliveryError) as caught:
                    SESProvider(from_email="noreply@example.org").send(MESSAGE)
                # boto3.client is shared: only the Secrets Manager client was made, never an SES one.
                self.assertEqual({call.args[0] for call in clients.call_args_list}, {"secretsmanager"})
                self.assertEqual(caught.exception.rate_signal.kind, SignalKind.PAUSE)

    def test_the_facade_reports_a_transient_failure(self):
        unreachable = EndpointConnectionError(endpoint_url="https://secretsmanager.us-west-2.amazonaws.com/")
        with self.secret_read(side_effect=unreachable), self.assertRaises(TransientEmailDeliveryError) as caught:
            deliver_email(MESSAGE)

        self.assertEqual(caught.exception.outcome, "transient")

    def test_a_refused_missing_or_malformed_secret_stays_permanent(self):
        failures = {
            "access denied": {"side_effect": client_error("AccessDeniedException", 400)},
            "secret missing": {"side_effect": client_error("ResourceNotFoundException", 400)},
            "field missing": {"return_value": {"SecretString": json.dumps({"access_key_id": "AKID"})}},
            "not json": {"return_value": {"SecretString": "not json"}},
        }
        for label, behaviour in failures.items():
            secret_store._read_credentials.cache_clear()
            with self.subTest(label), self.secret_read(**behaviour):
                with self.assertRaisesMessage(PermanentEmailDeliveryError, "AWS SES credentials are not configured."):
                    SESProvider(from_email="noreply@example.org").send(MESSAGE)

    def test_the_credential_error_says_whether_a_retry_can_help(self):
        with self.secret_read(side_effect=client_error("ThrottlingException", 400)):
            with self.assertRaises(Exception) as busy:
                resolve_aws_credentials("ses")
        secret_store._read_credentials.cache_clear()
        with self.secret_read(side_effect=client_error("AccessDeniedException", 400)):
            with self.assertRaises(Exception) as refused:
                resolve_aws_credentials("ses")

        self.assertEqual((busy.exception.transient, refused.exception.transient), (True, False))
        self.assertIsNone(busy.exception.__cause__)
