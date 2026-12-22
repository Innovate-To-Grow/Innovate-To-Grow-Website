"""Permission and validation changes between discovery, preview, approval and execution."""

from unittest.mock import patch

from django.contrib import admin
from django.core.exceptions import ValidationError

from apps.cms.models import CMSPage
from apps.core.models import SMTPProviderConfig
from apps.dynamic_forms.admin.form_views import delete
from apps.dynamic_forms.tests.helpers import make_form
from apps.event.models import EventRegistration
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.tools.admin.inlines import plan
from apps.projects.models import Semester

from .. import decide, make_semester
from . import EXECUTE, WorkflowTests, args


def restrict_bound_form(ma, *, invalid_password=False):
    original = ma.get_form

    def make(request, *args, **kwargs):
        base = original(request, *args, **kwargs)

        class RestrictedForm(base):
            def __init__(self, *values, **options):
                super().__init__(*values, **options)
                if self.is_bound and not invalid_password:
                    self.fields["name" if "name" in self.fields else "year"].disabled = True

            def clean_password(self):
                if invalid_password:
                    raise ValidationError("The saved value protected-credential is invalid.")
                return self.cleaned_data["password"]

        return RestrictedForm

    return patch.object(ma, "get_form", side_effect=make)


class ReauthorizationTests(WorkflowTests):
    def test_page_hidden_by_the_admin_cannot_be_read_overwritten_or_deleted(self):
        page = CMSPage.objects.create(title="Original", route="/test", slug="test")
        ma = admin.site._registry[CMSPage]
        data = {"page_id": str(page.pk)}
        with patch.object(ma, "get_queryset", return_value=CMSPage.objects.none()):
            self.assertIn("No CMS page", self.fails("cms_get_page", data))
            self.assertIn("unavailable", self.refused("cms.import", pages=[{"slug": page.slug, "title": "New"}]))
        with patch.object(ma, "get_deleted_objects", return_value=([], {}, {"blocks"}, [])):
            self.assertIn("related rows", self.fails("cms_delete_page", data))
        page.refresh_from_db()
        self.assertEqual(page.title, "Original")
        self.assertFalse(McpApproval.objects.exists())

    def test_action_menu_rechecked_after_making_the_selection_request(self):
        self.opt_in()
        ma = admin.site._registry[CMSPage]
        page = CMSPage.objects.create(title="Demo", route="/demo", slug="demo")
        original_pages = set(CMSPage.objects.values_list("pk", flat=True))
        call = args("cms.CMSPage.duplicate_pages", pks=[str(page.pk)])
        decide(self.ok(EXECUTE, call), self.admin)
        original = ma.get_actions

        def hide_on_selection(request):
            return {} if "action" in request.POST else original(request)

        with patch.object(ma, "get_actions", side_effect=hide_on_selection):
            self.assertIn("not available", self.fails(EXECUTE, call))
        self.assertEqual(set(CMSPage.objects.values_list("pk", flat=True)), original_pages)
        with patch.object(ma, "get_actions", return_value={}):
            self.assertIn("not available", self.refused("cms.export", all=True))
        with patch.object(admin.site._registry[EventRegistration], "get_actions", return_value={}):
            self.assertIn("not available", self.refused("tickets.send", pks=["1"]))

    def test_changed_field_visibility_editability_and_inline_policy(self):
        ma = admin.site._registry[Semester]
        obj = make_semester()
        target = {"model": "projects.Semester", "pk": str(obj.pk)}
        with patch.object(ma, "get_exclude", return_value=("year",)):
            self.assertIn("not visible", self.fails("search_records", {"model": target["model"], "fields": ["year"]}))
        with restrict_bound_form(ma):
            self.assertIn("not editable", self.fails("update_record", {**target, "values": {"year": 2040}}))
        row = {"values": {"project_title": "New"}}
        with patch.object(plan, "is_writable_target", return_value=False):
            refused = self.fails("update_record", {**target, "values": {}, "inlines": {"projects.Project": [row]}})
            self.assertIn("read-only over MCP", refused)
            result = self.ok("update_record", {**target, "values": {"year": 2025}})
            self.assertEqual(result["pk"], str(obj.pk))
        obj.refresh_from_db()
        self.assertEqual(obj.year, 2025)

    def test_protected_form_rechecks_fields_and_masks_credential_validation_errors(self):
        self.opt_in()
        provider = SMTPProviderConfig.objects.create(
            name="Original", host="localhost", username="service", password="protected-credential", is_active=False
        )
        ma = admin.site._registry[SMTPProviderConfig]
        params = args("core.SMTPProviderConfig.change", pk=str(provider.pk), values={"name": "New"})
        with restrict_bound_form(ma):
            self.assertIn("not editable", self.fails(EXECUTE, params))
        with restrict_bound_form(ma, invalid_password=True):
            self.assertIn("Check the saved credential", self.fails(EXECUTE, params))
        provider.refresh_from_db()
        self.assertEqual(provider.name, "Original")
        self.assertNotIn("protected-credential", str(list(McpCallLog.objects.values())))
        self.assertFalse(McpApproval.objects.exists())

    def test_form_delete_rechecks_blockers_even_after_preflight(self):
        form = make_form(owner=self.admin)
        call = args("forms.delete", pk=str(form.pk))
        decide(self.ok(EXECUTE, call), self.admin)
        with patch.object(delete, "_delete", return_value=["A new placement uses the form."]):
            self.assertIn("new placement", self.fails(EXECUTE, call))
        form.refresh_from_db()
