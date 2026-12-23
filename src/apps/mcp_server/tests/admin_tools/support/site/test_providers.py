from types import SimpleNamespace
from unittest.mock import PropertyMock, patch
from uuid import uuid4

from django.apps import apps
from django.contrib import admin
from django.core.cache import cache
from django.db import transaction

from apps.core.models import AWSCredentialConfig, GmailApiProviderConfig, MicrosoftGraphProviderConfig
from apps.mcp_server.services.operations.site import providers as p

from ..paired.browser import url
from ..workflows import WorkflowTests


class ProviderTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.opt_in()
        self.report = SimpleNamespace(summary=lambda: "Complete", token_ok=True, failed=False, recorded=True)
        self.check = SimpleNamespace(pk=uuid4(), verdict="compliant")
        self.enterContext(
            patch("botocore.client.BaseClient._make_api_call", side_effect=AssertionError("no AWS calls"))
        )

    def test_configuration_activation_and_inactive_deletion(self):
        cls = apps.get_model(p.AI)
        first = cls.objects.create(name="Original", is_active=True)
        other = cls.objects.create(name="Other", is_active=False)
        self.assertIn("does not allow", self.refused("intelligence.delete", pk=str(first.pk)))
        self.apply(p.AI + ".activate", pk=str(other.pk))
        first.refresh_from_db()
        self.assertFalse(first.is_active)
        self.apply("intelligence.delete", pk=str(first.pk))
        self.assertFalse(cls.objects.filter(pk=first.pk).exists())

    def test_credentials_switch_the_same_active_row_as_the_post_only_action(self):
        self.client.force_login(self.admin)
        for label in ("core.GoogleCredentialConfig", "core.GmailAccessAccount", p.AWS):
            with self.subTest(label=label):
                model = apps.get_model(label)
                current = model.objects.create(name="Existing", is_active=True)
                target = model.objects.create(name="Alternative", is_active=False)
                with transaction.atomic():
                    self.assertEqual(self.client.post(url(model, "activate_this_config", target.pk)).status_code, 302)
                    expected = model.objects.get(is_active=True).pk
                    transaction.set_rollback(True)
                cache.clear()
                self.assertEqual(expected, target.pk)
                self.assertEqual(model.objects.get(is_active=True).pk, current.pk)
                self.apply(label + ".activate", pk=str(target.pk))
                self.assertEqual(model.objects.get(is_active=True).pk, expected)
                self.assertIn("does not allow", self.refused(label + ".delete", pk=str(target.pk)))

    def test_bedrock_and_credential_metadata(self):
        obj = AWSCredentialConfig.objects.create(name="Compute", is_active=False, secret_access_key="sensitive-value")
        pk = str(obj.pk)
        self.assertNotIn("sensitive-value", str(self.inspect(p.AWS + ".records", pk=pk)))
        self.apply(p.AWS + ".activate", pk=pk)
        obj.refresh_from_db()
        self.assertTrue(obj.is_active)
        with patch.object(admin.site._registry[AWSCredentialConfig], "run_bedrock_probe") as send:
            self.inspect("providers.bedrock", pk=pk)
            send.assert_not_called()
            self.apply("providers.bedrock", pk=pk)
            send.assert_called_once()

    def test_ai_probe_validates_form_and_requires_installed_key(self):
        cls = apps.get_model(p.LLM)
        provider = cls.objects.create(name="DeepSeek", preset=cls.Preset.DEEPSEEK)
        data = {"pk": str(provider.pk), "model_id": "deepseek-chat"}
        self.assertIn("installed key", self.refused("providers.test_ai", **data))
        with (
            patch.object(cls, "key_configured", new_callable=PropertyMock, return_value=True),
            patch.object(admin.site._registry[cls], "_run_probe") as send,
        ):
            self.assertIn("Invalid model", self.refused("providers.test_ai", **dict(data, model_id=" " * 270)))
            self.apply("providers.test_ai", **data)
            send.assert_called_once()
            self.assertEqual(send.call_args.args[0].user, self.admin)

    def test_graph_permission_cooldown_and_access_evidence(self):
        obj = MicrosoftGraphProviderConfig.objects.create(name="Graph", tenant_id=uuid4(), client_id=uuid4())
        pk = str(obj.pk)
        self.assertTrue(self.refused("providers.graph_access", pk=pk))
        with patch.object(p.graph_permissions, "cooldown_seconds", return_value=15):
            self.assertIn("wait", self.refused("providers.graph_permissions", pk=pk))
        with (
            patch.object(p.graph, "precondition_problem", return_value=""),
            patch.object(p.graph, "run_and_record", return_value=(self.report, self.check)) as send,
            patch.object(
                p.graph_permissions.permissions, "run_and_record", return_value=(self.report, self.check)
            ) as verify,
        ):
            result = self.apply("providers.graph_access", pk=pk)
            self.assertEqual(result["verdict"], "compliant")
            self.assertEqual(send.call_args.kwargs["run_by"], self.admin)
            self.assertTrue(self.apply("providers.graph_permissions", pk=pk)["token_ok"])
            self.assertEqual(verify.call_args.kwargs["checked_by"], self.admin)

    def test_gmail_preconditions_and_run(self):
        obj = GmailApiProviderConfig.objects.create(name="Workspace")
        data = {"pk": str(obj.pk), "breadth": True, "send": False}
        self.assertTrue(self.refused("providers.gmail_access", **data))
        with (
            patch.object(p.gmail, "precondition_problem", return_value=""),
            patch.object(p.gmail, "run_access_check", return_value=self.report) as check,
        ):
            self.assertTrue(self.apply("providers.gmail_access", **data)["recorded"])
            check.assert_called_once_with(obj, breadth=True, send=False)
            with patch.object(p.gmail.AccessCheckForm, "is_valid", return_value=False):
                self.assertIn("Invalid Gmail", self.refused("providers.gmail_access", **data))
