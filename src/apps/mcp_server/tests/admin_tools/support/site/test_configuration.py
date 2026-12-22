from unittest.mock import patch
from uuid import uuid4

from django.apps import apps
from django.utils import timezone

from apps.core.models import GmailApiProviderConfig, GmailApiSubject, MicrosoftGraphMailboxScope, SMTPProviderConfig
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.operations.site import configuration as cfg

from .. import decide
from ..workflows import DESCRIBE, EXECUTE, WorkflowTests, args


class ConfigurationTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.opt_in()
        self.enterContext(
            patch("botocore.client.BaseClient._make_api_call", side_effect=AssertionError("no AWS calls"))
        )

    def test_smtp_excludes_secrets_and_destination_preserves_credential(self):
        obj = SMTPProviderConfig.objects.create(
            name="Email", host="localhost", username="login", password="protected-credential", is_active=False
        )
        pk = str(obj.pk)
        operation = cfg.SMTP + ".change"
        fields = self.ok(DESCRIBE, {"operation": operation, "pk": pk})["fields"]
        self.assertEqual({f["name"] for f in fields}, {"name", "is_active", "timeout"})
        for key in ("password", "host", "username"):
            self.assertIn("Invalid operation", self.refused(operation, pk=pk, values={key: "untrusted"}))
        self.apply(operation, pk=pk, values={"name": "New"})
        obj.refresh_from_db()
        self.assertEqual((obj.name, obj.password), ("New", "protected-credential"))
        self.assertNotIn(obj.password, str(list(McpApproval.objects.values())))
        self.assertNotIn(obj.password, str(list(McpCallLog.objects.values())))
        self.apply(cfg.SMTP + ".delete", pk=pk)
        self.assertFalse(SMTPProviderConfig.objects.exists())

    def test_gmail_configuration_including_allowlist_and_object_metadata(self):
        operation = cfg.GMAIL + ".add"
        meta = self.ok(DESCRIBE, {"operation": operation})
        self.assertEqual(meta["inlines"][0]["model"], "core.GmailApiSubject")
        patch_row = {"values": {"subject": "Email@Example.com"}}
        invalid = {**patch_row, "values": {"subject": "new@example.com", "verified_at": "2026-03-15"}}
        self.assertIn(
            "not approved",
            self.refused(
                operation, values={"name": "Workspace", "is_active": False}, inlines={"core.GmailApiSubject": [invalid]}
            ),
        )
        pk = self.apply(
            operation, values={"name": "Workspace", "is_active": False}, inlines={"core.GmailApiSubject": [patch_row]}
        )["pk"]
        saved = GmailApiSubject.objects.get()
        self.assertEqual(saved.subject, "email@example.com")
        view = self.inspect(cfg.GMAIL + ".records", pk=pk)["records"][0]
        self.assertEqual(view["inlines"][0]["pk"], str(saved.pk))
        self.assertIn(
            "inline",
            self.refused(cfg.GMAIL + ".change", pk=pk, values={}, inlines={"core.GmailApiSubject": [patch_row]}),
        )
        self.assertIn("Specify", self.refused(cfg.GMAIL + ".change", pk=pk, values={}))
        self.apply(
            cfg.GMAIL + ".change",
            pk=pk,
            values={},
            inlines={"core.GmailApiSubject": [{"delete": True, "pk": str(saved.pk)}]},
        )
        self.assertFalse(GmailApiSubject.objects.exists())

    def test_graph_parent_only_change_obeys_formset_guard(self):
        row = {
            "values": {"mailbox": "desk@example.com", "permission": "send"},
        }
        values = {"name": "Graph", "is_active": False, "tenant_id": str(uuid4()), "client_id": str(uuid4())}
        pk = self.apply(cfg.GRAPH + ".add", values=values, inlines={"core.MicrosoftGraphMailboxScope": [row]})["pk"]
        self.assertEqual(MicrosoftGraphMailboxScope.objects.get().mailbox, "desk@example.com")
        with patch(
            "apps.core.admin.service_credentials.microsoft_graph.scope.email_stop_reason",
            return_value="Would break mail",
        ):
            self.assertIn("Would break mail", self.refused(cfg.GRAPH + ".change", pk=pk, values={"name": "changed"}))

    def test_protected_grant_change_after_approval(self):
        config = GmailApiProviderConfig.objects.create(name="Gmail")
        params = args(cfg.GMAIL + ".change", pk=str(config.pk), values={"name": "Rename"})
        decide(self.ok(EXECUTE, params), self.admin)
        GmailApiSubject.objects.create(config=config, subject="office@example.com")
        self.assertIn("changed", self.fails(EXECUTE, params))

    def test_ai_changing_endpoint_warns_and_disables_config(self):
        model = apps.get_model(cfg.LLM)
        obj = model.objects.create(name="One", preset=model.Preset.DEEPSEEK, key_secret_ref="ref", key_version_id="ver")
        payload = args(cfg.LLM + ".change", pk=str(obj.pk), values={"preset": model.Preset.BEDROCK})
        info, result = self.approved(EXECUTE, payload)
        self.assertIn("saved key", info["warning"])
        obj.refresh_from_db()
        self.assertFalse(obj.key_configured)

    def test_maintenance_clear_has_no_password_input(self):
        obj = apps.get_model("core.SiteMaintenanceControl").objects.create(bypass_password="test-placeholder")
        self.apply("site.clear_bypass", pk=str(obj.pk))
        obj.refresh_from_db()
        self.assertFalse(obj.bypass_password)

    def test_revoke_by_row_id_without_any_token_data(self):
        outstanding = apps.get_model("token_blacklist.OutstandingToken")
        blocked = apps.get_model("token_blacklist.BlacklistedToken")
        row = outstanding.objects.create(
            user=self.admin, jti="internal-reference", token="internal-credential", expires_at=timezone.now()
        )
        pk = str(row.pk)
        self.assertNotIn(row.token, str(self.inspect("token_blacklist.OutstandingToken.records", pk=pk)))
        result = self.apply("token_blacklist.BlacklistedToken.add", outstanding_id=pk)
        self.assertEqual(blocked.objects.get(pk=result["pk"]).token_id, row.pk)
        other = outstanding.objects.create(
            user=self.admin, jti="another-reference", token="another-credential", expires_at=timezone.now()
        )
        self.apply("token_blacklist.BlacklistedToken.change", pk=result["pk"], outstanding_id=str(other.pk))
        self.assertEqual(blocked.objects.get(pk=result["pk"]).token_id, other.pk)
        self.assertNotIn(other.token, str(list(McpApproval.objects.values())))
        self.assertNotIn(other.jti, str(list(McpApproval.objects.values())))
        self.assertNotIn(row.token, str(list(McpApproval.objects.values())))
        self.assertNotIn(row.jti, str(list(McpApproval.objects.values())))
        self.apply("token_blacklist.BlacklistedToken.delete_selected", pks=[result["pk"]])
        self.assertFalse(blocked.objects.exists())
