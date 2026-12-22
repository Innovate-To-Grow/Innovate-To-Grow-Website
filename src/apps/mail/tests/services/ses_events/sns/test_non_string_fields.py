"""An unsigned envelope with a list/object field is refused (403), not a 500."""

import json

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.mail.services.sns.signature import SnsVerificationError, verify_sns_message


class NonStringFieldTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_verify_rejects_unhashable_topic_arn(self):
        for value in ([], {}, ["arn"], 5):
            with self.assertRaises(SnsVerificationError):
                verify_sns_message({"TopicArn": value, "Type": "Notification"}, allowed_topic_arns={"arn:aws:sns:x"})

    def test_verify_rejects_other_non_string_fields(self):
        for field in ("SigningCertURL", "Signature", "SignatureVersion", "Type"):
            with self.assertRaises(SnsVerificationError):
                verify_sns_message({field: []}, allowed_topic_arns={"arn:aws:sns:x"})

    @override_settings(SES_SNS_TOPIC_ARN="arn:aws:sns:us-west-2:123456789012:events")
    def test_webhook_answers_403(self):
        for value in ([], {"a": 1}):
            response = self.client.post(
                "/mail/ses/events/",
                data=json.dumps({"TopicArn": value, "Type": "Notification"}),
                content_type="text/plain",
            )
            self.assertEqual(response.status_code, 403)
