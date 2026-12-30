"""Exercise every generic write with both a signed-in Admin and an OAuth connection on the same data."""

from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.apps import apps
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.db import transaction
from django.test import override_settings
from django.utils import timezone

from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.operations.adapters.forms import FORMS
from apps.mcp_server.services.operations.inventory.registry import inventory
from apps.mcp_server.services.operations.site.configuration import CONFIG, INSTALL_IN_ADMIN

from ..workflows import EXECUTE, WorkflowTests, args
from . import protected
from .browser import outcome, submit, url
from .cases import change_only, deletion_only, form_cases, view_only


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class PairedFormTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.opt_in()
        self.client.force_login(self.admin)
        self.enterContext(override_settings(MEDIA_ROOT=self.enterContext(TemporaryDirectory())))
        self.matrix = inventory()

    def models_for(self, tool):
        return {row.model for row in self.matrix if row.kind == "model" and row.path == tool}

    def test_fixtures_cover_every_registered_generic_write(self):
        adds = set(form_cases())
        changes = {obj._meta.label for obj, _ in change_only()}
        self.assertSetEqual(adds, self.models_for("create_record"))
        self.assertSetEqual(adds | changes, self.models_for("update_record"))

    def read_record(self, obj):
        target = {"model": obj._meta.label, "pk": str(obj.pk)}
        for tool in ("get_record", "get_record_history"):
            reply = self.ok(tool, target)
            self.assertEqual({name: reply[name] for name in target}, target)
            self.assertIn("admin_url", reply)

    def test_read_only_records(self):
        self.grant("read")
        for obj in view_only():
            with self.subTest(model=obj._meta.label):
                self.read_record(obj)

    def assert_history(self, model, pk, flag):
        rows = LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(model, for_concrete_model=False),
            object_id=str(pk),
            user=self.admin,
            action_flag=flag,
        )
        self.assertTrue(rows.exists(), f"Missing Admin history on {model._meta.label}.")

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
    def execute(self, tool, data):
        result = self.ok(tool, data)
        if result.get("status") == "approval_required":
            result = self.finish(result, tool, data)
        self.assertTrue(
            McpCallLog.objects.filter(
                actor=self.admin, tool=tool, status="success", connection=self.connection
            ).exists()
        )
        return result

    def paired_submit(self, model, pk, values, *, adapter=False):
        rows = model._base_manager.all()
        before = list(rows.values_list("pk", flat=True))

        def saved():
            return rows.get(pk=pk) if pk else rows.exclude(pk__in=before).get()

        with transaction.atomic():
            page = submit(self.client, model, pk, values)
            self.assertEqual(page.status_code, 302, getattr(page, "context_data", {}).get("errors"))
            baseline = saved()
            expected = outcome(baseline)
            self.assert_history(model, baseline.pk, CHANGE if pk else ADDITION)
            transaction.set_rollback(True)
        cache.clear()
        data = {"model": model._meta.label, "values": values}
        if pk:
            data["pk"] = str(pk)
        if adapter:
            name = data.pop("model") + (".change" if pk else ".add")
            if pk and name == "dynamic_forms.DynamicForm.change":
                data["draft_revision"] = rows.get(pk=pk).draft_revision
            self.execute(EXECUTE, args(name, **data))
        else:
            self.execute("update_record" if pk else "create_record", data)
        actual = saved()
        self.assertDictEqual(outcome(actual), expected)
        if model._meta.label in self.models_for("get_record"):
            self.read_record(actual)
        self.assert_history(model, actual.pk, CHANGE if pk else ADDITION)
        return actual

    def paired_delete(self, obj, *, adapter=False):
        model, pk = type(obj), obj.pk
        if not adapter:
            self.read_record(obj)
        rows = model._base_manager.filter(pk=pk)
        with transaction.atomic():
            resp = self.client.post(url(model, "delete", pk), {"post": "yes"})
            self.assertEqual(resp.status_code, 302)
            self.assertFalse(rows.exists())
            self.assert_history(model, pk, DELETION)
            transaction.set_rollback(True)
        cache.clear()
        if adapter:
            self.execute(EXECUTE, args(model._meta.label + ".delete", pk=str(pk)))
        else:
            self.execute("delete_record", {"model": model._meta.label, "pk": str(pk)})
        self.assertFalse(rows.exists())
        self.assert_history(model, pk, DELETION)

    def test_add_change_and_delete(self):
        for label, (add, change) in form_cases().items():
            with self.subTest(model=label), transaction.atomic():
                cache.clear()
                model = apps.get_model(label)
                if label in {"cms.AppPageContent", "cms.SiteSettings", "core.SiteMaintenanceControl"}:
                    model.objects.all().delete()
                obj = self.paired_submit(model, None, add)
                obj = self.paired_submit(model, obj.pk, change)
                if label in self.models_for("delete_record"):
                    self.paired_delete(obj)
                transaction.set_rollback(True)

    def test_existing_records(self):
        for obj, values in change_only():
            with self.subTest(model=obj._meta.label):
                self.paired_submit(type(obj), obj.pk, values)

    def test_delete_only_models(self):
        records = deletion_only(self.admin)
        self.assertSetEqual(
            {obj._meta.label for obj in records}, self.models_for("delete_record") - self.models_for("create_record")
        )
        for obj in records:
            with self.subTest(model=obj._meta.label), transaction.atomic():
                cache.clear()
                self.paired_delete(obj)
                transaction.set_rollback(True)

    @patch("botocore.client.BaseClient._make_api_call", side_effect=AssertionError("external access"))
    def test_all_protected_forms(self, provider):
        cases = protected.cases()
        self.assertSetEqual(
            set(cases), {label for label, modes in FORMS.items() if "a" in modes} | (set(CONFIG) - INSTALL_IN_ADMIN)
        )
        for label, (add, change) in cases.items():
            with self.subTest(model=label), transaction.atomic():
                cache.clear()
                model = apps.get_model(label)
                if label in {"authn.MemberSheetSyncConfig", "helpdesk.HelpdeskSettings", "helpdesk.SLATarget"}:
                    model.objects.all().delete()
                obj = self.paired_submit(model, None, add, adapter=True)
                if change:
                    obj = self.paired_submit(model, obj.pk, change, adapter=True)
                if label in CONFIG:
                    self.paired_delete(obj, adapter=True)
                transaction.set_rollback(True)
        provider.assert_not_called()

    @patch("botocore.client.BaseClient._make_api_call", side_effect=AssertionError("external access"))
    def test_protected_change_only(self, provider):
        rows = protected.changes(self.admin)
        self.enterContext(patch.object(timezone, "now", return_value=timezone.now()))
        self.assertSetEqual(
            {obj._meta.label for obj, _ in rows},
            {label for label, modes in FORMS.items() if modes == "c"} | INSTALL_IN_ADMIN | {"mail.SmsConfig"},
        )
        for obj, values in rows:
            with self.subTest(model=obj._meta.label), transaction.atomic():
                cache.clear()
                updated = self.paired_submit(type(obj), obj.pk, values, adapter=True)
                if obj._meta.label in INSTALL_IN_ADMIN:
                    self.paired_delete(updated, adapter=True)
                transaction.set_rollback(True)
        provider.assert_not_called()
