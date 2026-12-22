"""``aws.quotas`` read failures against stubbed clients: unknown identities, a missing spend limit, unreachable
endpoints and odd error codes all end in a safe ``QuotaReadError`` text (error code and IAM action only)."""

from unittest.mock import patch

import boto3
from botocore.exceptions import EndpointConnectionError
from botocore.stub import Stubber
from django.test import SimpleTestCase

from apps.core.services.aws import quotas

from .test_discovery import CREDS, NUMBER, REGION, SPEND, number

SENDER = {
    "SenderIdArn": f"arn:aws:sms-voice:{REGION}:123456789012:sender-id/OTHER/US",
    "SenderId": "OTHER",
    "IsoCountryCode": "US",
    "MessageTypes": ["TRANSACTIONAL"],
    "MonthlyLeasingPrice": "0",
    "DeletionProtectionEnabled": False,
    "Registered": True,
}


class QuotaReadFailureTests(SimpleTestCase):
    def setUp(self):
        self.clients = {}
        patcher = patch.object(quotas.boto3, "client", side_effect=lambda service, **_: self.clients[service])
        patcher.start()
        self.addCleanup(patcher.stop)

    def stub(self, service):
        session = boto3.session.Session(aws_access_key_id="x", aws_secret_access_key="y", region_name=REGION)
        client = session.client(service)
        stubber = Stubber(client)
        stubber.activate()
        self.addCleanup(stubber.deactivate)
        self.clients[service] = client
        return stubber

    def test_an_unreachable_ses_endpoint_is_reported_without_a_v1_fallback(self):
        self.stub("sesv2")
        with (
            patch.object(
                self.clients["sesv2"], "get_account", side_effect=EndpointConnectionError(endpoint_url="https://x")
            ),
            self.assertRaises(quotas.QuotaReadError) as caught,
        ):
            quotas.read_ses_account(CREDS, timeout=1)

        self.assertEqual(str(caught.exception), "unreachable: ses:GetAccount")
        self.assertNotIn("ses", self.clients)

    def test_an_error_code_that_is_not_a_plain_name_is_not_echoed(self):
        self.stub("sesv2").add_client_error("get_account", "<script>alert(1)</script>", http_status_code=403)
        self.stub("ses").add_client_error("get_send_quota", "AccessDenied", http_status_code=403)

        with self.assertRaises(quotas.QuotaReadError) as caught:
            quotas.read_ses_account(CREDS, timeout=1)

        self.assertEqual(str(caught.exception), "Error: ses:GetAccount; AccessDenied: ses:GetSendQuota")

    def test_an_origination_number_missing_from_every_page_is_reported(self):
        stubber = self.stub("pinpoint-sms-voice-v2")
        stubber.add_response("describe_phone_numbers", {"PhoneNumbers": [number("+15550199")], "NextToken": "n"})
        stubber.add_response("describe_phone_numbers", {"PhoneNumbers": []}, {"NextToken": "n"})

        with self.assertRaises(quotas.QuotaReadError) as caught:
            quotas.read_sms_limits(CREDS, NUMBER, timeout=1)

        self.assertEqual(str(caught.exception), "origination number not found: sms-voice:DescribePhoneNumbers")
        stubber.assert_no_pending_responses()

    def test_an_unknown_sender_id_is_reported(self):
        self.stub("pinpoint-sms-voice-v2").add_response("describe_sender_ids", {"SenderIds": [SENDER]})

        with self.assertRaises(quotas.QuotaReadError) as caught:
            quotas.read_sms_limits(CREDS, "I2G", timeout=1)

        self.assertEqual(str(caught.exception), "sender ID not found: sms-voice:DescribeSenderIds")

    def test_a_sender_id_matches_by_arn_and_without_case(self):
        for origination in ("other", SENDER["SenderIdArn"]):
            with self.subTest(origination):
                stubber = self.stub("pinpoint-sms-voice-v2")
                stubber.add_response("describe_sender_ids", {"SenderIds": [SENDER]})
                stubber.add_response("describe_spend_limits", SPEND)

                limits = quotas.read_sms_limits(CREDS, origination, timeout=1)

                self.assertEqual((limits.number_type, limits.sms_rate, limits.spend_limit), ("SENDER_ID", None, 100))

    def test_a_refused_identity_read_names_the_action(self):
        self.stub("pinpoint-sms-voice-v2").add_client_error(
            "describe_phone_numbers", "AccessDeniedException", http_status_code=403
        )

        with self.assertRaises(quotas.QuotaReadError) as caught:
            quotas.read_sms_limits(CREDS, NUMBER, timeout=1)

        self.assertEqual(str(caught.exception), "AccessDeniedException: sms-voice:DescribePhoneNumbers")

    def test_without_a_text_spend_limit_the_spend_fields_stay_empty(self):
        stubber = self.stub("pinpoint-sms-voice-v2")
        stubber.add_response("describe_phone_numbers", {"PhoneNumbers": [number()]})
        voice = {"Name": "VOICE_MESSAGE_MONTHLY_SPEND_LIMIT", "EnforcedLimit": 5, "MaxLimit": 50, "Overridden": False}
        stubber.add_response("describe_spend_limits", {"SpendLimits": [voice]})

        limits = quotas.read_sms_limits(CREDS, NUMBER, timeout=1)

        self.assertEqual((limits.sms_rate, limits.spend_limit, limits.spend_max, limits.warning), (3, None, None, ""))
