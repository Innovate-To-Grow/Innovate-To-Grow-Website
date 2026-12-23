from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone

from apps.authn.models import ContactEmail
from apps.core.models import EmailBounce, OutboundEmail, OutboundEmailAttempt
from apps.event.tests.helpers import make_member
from apps.mail.models import BouncedAddress, BouncedAddressAction, EmailCampaign
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.operations.mail import monitoring, review
from apps.mcp_server.tests.admin.approvals_base import decide_url
from apps.mcp_server.tests.helpers import decide

from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args


class MonitoringTests(WorkflowTests):
    def test_monitoring_reports_and_error_redaction(self):
        campaign = EmailCampaign.objects.create(name="Demo", subject="Test", body="Hi")
        row = OutboundEmail.objects.create(
            recipient="to@example.org",
            campaign_id=campaign.pk,
            last_error="Secret provider text",
            status="failed",
            provider="ses",
            subject="Private subject",
        )
        OutboundEmailAttempt.objects.create(email=row, outcome="permanent", error_message="Secret provider text")
        EmailBounce.objects.create(
            email=row,
            mailbox="info@example.org",
            received_at=timezone.now(),
            dedupe_key="b1",
            ndr_graph_id="b",
            campaign_id=campaign.pk,
            classification="hard",
        )
        for kind in ("overview", "emails", "bounces"):
            with self.subTest(kind=kind):
                report = self.inspect("monitor.report", report=kind, query={"range": "7d"})
                self.assertNotIn("Secret provider", str(report))
                self.assertNotIn("Private subject", str(report))
                if kind != "overview":
                    self.assertEqual(report["total"], 1)
        data = self.inspect("monitor.email", email_id=str(row.pk))
        self.assertNotIn("Secret provider", str(data))
        self.assertEqual(len(data["bounces"]), 1)
        self.assertEqual(len(data["attempts"]), 1)
        self.assertIn("Record not found", self.fails(PREVIEW, args("monitor.email", email_id=str(uuid4()))))
        report = self.inspect("monitor.campaign", pk=str(campaign.pk))
        self.assertEqual(report["monitoring"]["failed_total"], 1)
        with patch.object(
            monitoring.ses, "get_delivery_dashboard_data", return_value={"problem_recipients": []}
        ) as load:
            self.assertIn("ses", self.inspect("monitor.report", report="ses"))
            load.assert_called_once()

    def test_processing_controls_and_form_rejections(self):
        self.opt_in()
        self.assertIn("time", self.refused("monitor.processing", action="rescan"))
        self.assertTrue(self.refused("monitor.processing", action="lookback", lookback_hours=-1))
        service = monitoring.bounce_processing
        with (
            patch.object(service, "active_reader", return_value=(object(), "a@example.org", "")),
            patch.object(service, "set_paused") as pause,
        ):
            self.apply("monitor.processing", action="pause")
            pause.assert_called_once_with("a@example.org", True)
            self.apply("monitor.processing", action="resume")
            self.assertFalse(pause.call_args.args[1])
        with patch.object(service, "active_reader", return_value=(None, "", "unavailable")):
            self.assertIn("unavailable", self.approved_fails(EXECUTE, args("monitor.processing", action="scan")))


class BounceTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.member = make_member(email="subject@example.org")
        self.row = BouncedAddress.objects.create(address="subject@example.org")
        self.single = "monitor.address_action"
        self.pk = str(self.row.pk)
        self.client.force_login(self.admin)

    def test_browse_export_refresh_rebuild(self):
        self.assertIn("actions", self.inspect("monitor.address", address_id=self.pk))
        self.assertEqual(self.inspect("monitor.addresses")["total"], 1)
        url = self.apply("monitor.export")["admin_url"]
        response = self.client.get(urlsplit(url).path)
        self.assertEqual(response.status_code, 200)
        self.assertIn(".xlsx", response["Content-Disposition"])
        self.assertIn("counted", self.apply("monitor.refresh"))
        self.assertIn("reclassified", self.apply("monitor.rebuild"))
        self.assertTrue(BouncedAddressAction.objects.filter(actor=self.admin, action="rebuild").exists())

    def test_availability_and_commit_time_fingerprints(self):
        self.assertIn("already open", self.refused(self.single, action="reopen", address_id=self.pk))
        data = args(self.single, action="dismiss", address_id=self.pk)
        decide(self.ok(EXECUTE, data), self.admin)
        ContactEmail.objects.filter(member=self.member).update(verified=False)
        self.assertIn("reviewed data changed", self.fails(EXECUTE, data))
        with patch.object(review.actions, "apply_action", side_effect=review.actions.StaleConfirmation):
            self.assertIn(
                "changed",
                self.approved_fails(EXECUTE, args(self.single, action="dismiss", address_id=self.pk, note="new")),
            )

    def test_bulk_action_is_reversible_and_skips_blocked_rows(self):
        pending = BouncedAddress.objects.create(address="other@example.org")
        ids = [self.pk, str(pending.pk)]
        self.assertIn("missing", self.refused("monitor.address_bulk", ids=[str(uuid4())], action="dismiss"))
        self.assertTrue(self.refused("monitor.address_bulk", ids=ids, action="delete_account"))
        self.apply(self.single, action="dismiss", address_id=self.pk, note="Reviewed")
        result = self.apply("monitor.address_bulk", ids=ids, action="dismiss", note="Reviewed")
        self.assertEqual(result["applied"], 1)
        self.assertEqual(result["skipped"][0]["pk"], self.pk)
        self.assertEqual(self.apply("monitor.address_bulk", ids=ids, action="reopen")["applied"], 2)

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
    def test_contact_replacement_needs_typed_address_and_human_attestation(self):
        new = "verified@example.org"
        data = args(
            self.single,
            address_id=self.pk,
            action="replace",
            attest_verified=True,
            new_role="primary",
            new_address=new,
            old_address="delete",
        )
        first = self.ok(EXECUTE, data)
        url = decide_url(McpApproval.objects.get(pk=first["approval_id"]))
        self.assertContains(self.client.get(url), "address_acknowledged")
        posted = {"decision": "approve", "confirmation_word": self.row.address}
        self.client.post(url, posted)
        self.assertEqual(self.ok(EXECUTE, data)["status"], "approval_required")
        self.client.post(url, {**posted, "address_acknowledged": "on"})
        self.assertIn("message", self.ok(EXECUTE, data))
        self.assertTrue(ContactEmail.objects.get(email_address=new).verified)
        self.assertEqual(self.member.get_primary_email(), new)

    def test_delete_review_shows_cascades_without_changing_anything(self):
        before = ContactEmail.objects.count()
        preview = self.inspect(self.single, address_id=self.pk, action="delete_account")
        self.assertTrue(preview["cascades"])
        self.assertEqual(preview["typed"], self.row.address)
        self.assertEqual(ContactEmail.objects.count(), before)
