"""Which CloudWatch dimensions the SES dashboard reads, in order, and the unavailable states when AWS cannot be read.

Account metrics come first, then the configured configuration set, then whatever dimension sets ``list_metrics``
discovers; a window without any datapoint still shows the account totals (all zero), and every AWS failure is a
labelled unavailable state rather than an admin 500.
"""

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError, EndpointConnectionError
from django.test import SimpleTestCase, override_settings

from apps.core.services.aws.credentials import AwsCredentialsError
from apps.mail.services.campaign.dashboard import fetch_ses_cloudwatch_metrics, fetch_suppressed_destinations
from apps.mail.services.campaign.dashboard.delivery_metrics_summary import METRICS

DASHBOARD = "apps.mail.services.campaign.dashboard"
NOW = datetime(2026, 6, 8, 12, 0, tzinfo=UTC)
EMPTY = {"MetricDataResults": [{"Id": "d0_attempts", "Timestamps": [NOW], "Values": [0.0]}]}


def _sends(count: float) -> dict:
    return {"MetricDataResults": [{"Id": "d0_attempts", "Timestamps": [NOW], "Values": [count]}]}


def _dimensions(call) -> list:
    return [query["MetricStat"]["Metric"]["Dimensions"] for query in call.kwargs["MetricDataQueries"]]


class CloudWatchDimensionOrderTests(SimpleTestCase):
    def fetch(self, client):
        with patch(f"{DASHBOARD}._cloudwatch_client", return_value=client):
            return fetch_ses_cloudwatch_metrics(days=7, now=NOW)

    @override_settings(SES_CONFIGURATION_SET_NAME=" itg-set ")
    def test_the_configuration_set_is_read_when_the_account_metrics_are_empty(self):
        client = MagicMock()
        client.get_metric_data.side_effect = [EMPTY, _sends(4.0)]

        payload = self.fetch(client)

        self.assertEqual(payload["metrics"]["source"], "CloudWatch SES configuration set: itg-set")
        self.assertEqual(payload["summary"]["attempts"], 4)
        account, config_set = client.get_metric_data.call_args_list
        self.assertEqual(_dimensions(account)[0], [])
        self.assertEqual(_dimensions(config_set)[0], [{"Name": "ConfigurationSet", "Value": "itg-set"}])
        client.get_paginator.assert_not_called()

    @override_settings(SES_CONFIGURATION_SET_NAME="")
    def test_discovered_dimension_sets_are_read_once_each_and_blank_dimensions_dropped(self):
        client = MagicMock()
        identity = [{"Name": "ses:from-domain", "Value": "example.com"}]
        client.get_paginator.return_value.paginate.return_value = [
            {"Metrics": [{"Dimensions": identity}, {"Dimensions": list(reversed(identity))}]},
            {"Metrics": [{"Dimensions": [{"Name": "ses:caller-identity", "Value": ""}]}, {}]},
        ]
        client.get_metric_data.side_effect = [EMPTY, _sends(2.0)]

        payload = self.fetch(client)

        client.get_paginator.assert_called_once_with("list_metrics")
        self.assertEqual(payload["metrics"]["source"], "CloudWatch discovered SES metrics")
        # The identity set is queried once per metric however often (and in whatever order) it is listed; a
        # dimension without a value is dropped rather than sent to CloudWatch.
        discovered = _dimensions(client.get_metric_data.call_args_list[1])
        self.assertEqual(sum(dims == identity for dims in discovered), len(METRICS))
        self.assertEqual({str(dims) for dims in discovered}, {str(identity), "[]"})
        self.assertEqual(payload["summary"]["attempts"], 2)

    @override_settings(SES_CONFIGURATION_SET_NAME="")
    def test_with_nothing_discovered_the_account_totals_are_shown_as_zero(self):
        client = MagicMock()
        client.get_paginator.return_value.paginate.return_value = [{"Metrics": []}]
        client.get_metric_data.return_value = EMPTY

        payload = self.fetch(client)

        self.assertTrue(payload["metrics"]["available"])
        self.assertEqual(payload["metrics"]["source"], "CloudWatch account SES metrics")
        self.assertEqual(payload["summary"]["attempts"], 0)
        self.assertEqual(client.get_metric_data.call_count, 1)

    @override_settings(SES_CONFIGURATION_SET_NAME="")
    def test_a_paged_answer_is_followed_to_the_last_page(self):
        client = MagicMock()
        client.get_metric_data.side_effect = [{**_sends(1.0), "NextToken": "page-2"}, _sends(5.0)]

        payload = self.fetch(client)

        self.assertEqual(payload["summary"]["attempts"], 6)
        first, second = client.get_metric_data.call_args_list
        self.assertNotIn("NextToken", first.kwargs)
        self.assertEqual(second.kwargs["NextToken"], "page-2")


@override_settings(SES_CONFIGURATION_SET_NAME="")
class CloudWatchUnavailableTests(SimpleTestCase):
    def assert_unavailable(self, payload, reason):
        self.assertFalse(payload["metrics"]["available"])
        self.assertEqual(payload["metrics"]["reason"], reason)
        self.assertEqual(payload["summary"]["attempts"], 0)
        self.assertEqual(len(payload["daily"]), 7)

    def test_missing_credentials_are_unconfigured(self):
        with patch(f"{DASHBOARD}._cloudwatch_client", side_effect=AwsCredentialsError("none")):
            self.assert_unavailable(fetch_ses_cloudwatch_metrics(days=7, now=NOW), "unconfigured")

    def test_a_broken_client_factory_is_an_error_not_a_crash(self):
        with patch(f"{DASHBOARD}._cloudwatch_client", side_effect=RuntimeError("boom")):
            self.assert_unavailable(fetch_ses_cloudwatch_metrics(days=7, now=NOW), "error")

    def test_an_aws_refusal_is_a_permission_state(self):
        client = MagicMock()
        client.get_metric_data.side_effect = ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "no"}}, "GetMetricData"
        )
        with patch(f"{DASHBOARD}._cloudwatch_client", return_value=client):
            self.assert_unavailable(fetch_ses_cloudwatch_metrics(days=7, now=NOW), "permission")

    def test_an_unexpected_read_failure_is_an_error_state(self):
        client = MagicMock()
        client.get_metric_data.side_effect = KeyError("Id")
        with patch(f"{DASHBOARD}._cloudwatch_client", return_value=client):
            self.assert_unavailable(fetch_ses_cloudwatch_metrics(days=7, now=NOW), "error")


class SuppressionListUnavailableTests(SimpleTestCase):
    def test_a_network_failure_is_an_aws_error_with_no_detail_shown(self):
        client = MagicMock()
        client.list_suppressed_destinations.side_effect = EndpointConnectionError(endpoint_url="https://internal")
        with (
            patch(f"{DASHBOARD}._sesv2_client", return_value=client),
            self.assertLogs(DASHBOARD, "WARNING") as logs,
        ):
            rows, meta = fetch_suppressed_destinations(days=7, now=NOW)

        self.assertEqual(rows, [])
        self.assertFalse(meta["available"])
        self.assertEqual((meta["reason"], meta["error_code"]), ("aws_error", "AwsError"))
        self.assertNotIn("internal", meta["error_message"])
        self.assertIn("https://internal", logs.output[0])

    def test_missing_credentials_and_a_broken_factory_are_told_apart(self):
        for error, reason in ((AwsCredentialsError("none"), "unconfigured"), (RuntimeError("boom"), "error")):
            with self.subTest(reason=reason), patch(f"{DASHBOARD}._sesv2_client", side_effect=error):
                rows, meta = fetch_suppressed_destinations(days=7, now=NOW)
                self.assertEqual((rows, meta["available"], meta["reason"]), ([], False, reason))
