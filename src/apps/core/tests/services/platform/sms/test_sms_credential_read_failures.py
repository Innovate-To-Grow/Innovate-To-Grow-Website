"""An SMS whose AWS credentials Secrets Manager could not hand out right now is a transient failure.

Every credential error used to become "AWS credentials are not configured." (Permanent), so a Secrets Manager blip
failed campaign texts for good and sign-in codes outright although nothing was sent (the SES path, s03-02, was fixed
the same way).
"""

from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

from apps.core.services.aws.credentials import AwsCredentialsError
from apps.core.services.aws.provider_outcomes import PROVIDER_OUTCOME_PERMANENT, PROVIDER_OUTCOME_TRANSIENT
from apps.core.services.aws.sms_errors import SmsDeliveryError
from apps.core.services.aws.sms_send import CREDENTIALS_MISSING, SmsSender, _client

SENDER = SmsSender(region="us-west-2", origination="+12095550100")
RESOLVE = "apps.core.services.aws.sms_send.resolve_aws_credentials"


class SmsCredentialReadFailureTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_a_secrets_manager_blip_is_transient(self):
        error = AwsCredentialsError("AWS credentials could not be read from Secrets Manager.", transient=True)
        with patch(RESOLVE, side_effect=error), self.assertRaises(SmsDeliveryError) as caught:
            _client(SENDER)
        self.assertEqual(caught.exception.outcome, PROVIDER_OUTCOME_TRANSIENT)
        self.assertNotEqual(str(caught.exception), CREDENTIALS_MISSING)

    def test_missing_or_refused_credentials_stay_permanent(self):
        error = AwsCredentialsError("AWS credentials could not be read from Secrets Manager.")
        with patch(RESOLVE, side_effect=error), self.assertRaises(SmsDeliveryError) as caught:
            _client(SENDER)
        self.assertEqual(caught.exception.outcome, PROVIDER_OUTCOME_PERMANENT)
        self.assertEqual(str(caught.exception), CREDENTIALS_MISSING)
