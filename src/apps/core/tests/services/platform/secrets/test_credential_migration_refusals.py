"""``migrate_aws_credentials`` refuses half-filled rows and incomplete cloud copies without changing either side or
echoing key material, and skips an empty standby row."""

import io
import json
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.core.models import AWSCredentialConfig

from .test_secret_store import ARN, KEYS


class CredentialMigrationRefusalTests(TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.exceptions.ResourceExistsException = type("ResourceExists", (Exception,), {})
        self.client.create_secret.return_value = {"ARN": ARN}
        self.client.get_secret_value.return_value = {"ARN": ARN, "SecretString": json.dumps(KEYS)}
        patcher = patch("apps.core.management.commands.migrate_aws_credentials.boto3.client", return_value=self.client)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_command(self):
        output = io.StringIO()
        call_command("migrate_aws_credentials", stdout=output)
        return output.getvalue()

    def assert_refused(self, config):
        with self.assertRaises(CommandError) as caught:
            self.run_command()
        self.assertIn(str(config.pk), str(caught.exception))
        for value in KEYS.values():
            self.assertNotIn(value, str(caught.exception))
        return caught.exception

    def test_a_row_with_only_half_of_a_key_pair_is_refused(self):
        config = AWSCredentialConfig.objects.create(name="Half", access_key_id=KEYS["access_key_id"])

        self.assert_refused(config)

        self.client.create_secret.assert_not_called()
        config.refresh_from_db()
        self.assertEqual(config.credentials_secret_arn, "")

    def test_an_active_row_with_no_credentials_at_all_is_refused(self):
        config = AWSCredentialConfig.objects.create(name="Empty", is_active=True)

        self.assert_refused(config)

        self.client.create_secret.assert_not_called()

    def test_an_empty_standby_row_is_skipped(self):
        AWSCredentialConfig.objects.create(name="Standby", is_active=False)

        self.assertIn("Verified 1 AWS credential configurations", self.run_command())

        self.client.create_secret.assert_not_called()
        self.client.get_secret_value.assert_not_called()

    def test_an_incomplete_cloud_copy_is_never_pinned(self):
        config = AWSCredentialConfig.objects.create(name="AWS", is_active=True, **KEYS)
        self.client.get_secret_value.return_value["SecretString"] = json.dumps({**KEYS, "secret_access_key": "  "})

        self.assert_refused(config)

        config.refresh_from_db()
        self.assertEqual((config.credentials_secret_arn, config.secret_access_key), ("", KEYS["secret_access_key"]))
