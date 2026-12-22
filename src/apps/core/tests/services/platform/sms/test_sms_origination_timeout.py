"""The origination-number lookup is bounded like an SMS send: one attempt, the SMS request timeout.

It runs inline in an SMS sign-in code request whenever the number is auto-detected and the cache entry is missing.
Its client used botocore's defaults (60 s connect and read timeouts, legacy retries of up to 5 attempts), so an
unreachable AWS End User Messaging held the request and a P0 slot for minutes instead of failing in about 10 s.
"""

from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.core.models import AWSCredentialConfig
from apps.core.models.base.delivery_rates import DeliveryChannel
from apps.core.services.aws.sms import resolve_origination_number
from apps.core.services.delivery_rates.rules.defaults import channel_settings


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class OriginationLookupTimeoutTests(TestCase):
    def setUp(self):
        cache.clear()
        AWSCredentialConfig.objects.create(
            name="AWS",
            is_active=True,
            access_key_id="aws-key",
            secret_access_key="aws-secret",
            default_region="us-west-2",
        )

    @patch("apps.core.services.aws.sms.boto3.client")
    def test_the_lookup_client_has_the_sms_timeout_and_no_retries(self, boto_client):
        client = MagicMock()
        client.describe_phone_numbers.return_value = {"PhoneNumbers": []}
        boto_client.return_value = client

        resolve_origination_number(refresh=True)

        config = boto_client.call_args.kwargs["config"]
        timeout = channel_settings(DeliveryChannel.SMS_SEND)["request_timeout_seconds"]
        self.assertEqual((config.connect_timeout, config.read_timeout), (timeout, timeout))
        self.assertLess(timeout, 60)
        self.assertEqual(config.retries["total_max_attempts"], 1)
