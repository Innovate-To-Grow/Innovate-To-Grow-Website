"""A malformed SNS URL is a SecurityValidationError like any other untrusted one, never a bare ValueError.

``urlparse`` raises ValueError for a malformed IPv6 host and ``.port`` for a port that is not a number from 0 to 65535,
before any check ran. The callers catch only SecurityValidationError, so a crafted SigningCertURL turned the SES
webhook's signature check into a 500 (and a server error for Smart limit) instead of a 403.
"""

import json

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from apps.core.utils.security import SecurityValidationError, validate_aws_sns_https_url

TOPIC_ARN = "arn:aws:sns:us-west-2:123456789012:ses-events"
MALFORMED = (
    "https://sns.us-west-2.amazonaws.com:abc/x.pem",
    "https://sns.us-west-2.amazonaws.com:70000/x.pem",
    "https://[sns.us-west-2.amazonaws.com/x.pem",
)


class MalformedSnsUrlTests(SimpleTestCase):
    def test_a_malformed_url_is_a_security_validation_error(self):
        for url in MALFORMED:
            with self.subTest(url), self.assertRaisesMessage(SecurityValidationError, "SNS URL is malformed"):
                validate_aws_sns_https_url(url)

    def test_a_well_formed_sns_url_still_passes(self):
        url = "https://sns.us-west-2.amazonaws.com:443/SimpleNotificationService-0123.pem"
        self.assertEqual(validate_aws_sns_https_url(url), url)


@override_settings(SES_SNS_TOPIC_ARN=TOPIC_ARN)
class SesWebhookMalformedCertUrlTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_a_malformed_signing_cert_url_is_refused_as_an_invalid_signature(self):
        for url in MALFORMED:
            envelope = {"Type": "Notification", "TopicArn": TOPIC_ARN, "SigningCertURL": url, "Signature": "x"}
            with self.subTest(url):
                response = self.client.post("/mail/ses/events/", data=json.dumps(envelope), content_type="text/plain")
                self.assertEqual(response.status_code, 403)
