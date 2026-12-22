from types import SimpleNamespace
from unittest import mock

from django import forms
from django.contrib import admin
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.test import TestCase

from apps.authn.models import Member
from apps.mail.models import EmailCampaign
from apps.mcp_server.services.tools.admin.bridge import fields, guard, serialize
from apps.mcp_server.services.tools.admin.catalog import admin_parts, form_fields
from apps.mcp_server.services.tools.core import PermissionDeniedError, ToolError
from apps.mcp_server.services.tools.core.admin_request import build_admin_request
from apps.mcp_server.tests.helpers import make_admin
from apps.projects.models import Semester

from ..support import make_semester


class GuardTests(TestCase):
    def run_raising(self, exc):
        return guard.guarded(mock.Mock(side_effect=exc))(None, {})

    def test_exceptions_become_tool_errors(self):
        with self.assertRaisesMessage(PermissionDeniedError, "I2G Admin does not allow this."):
            self.run_raising(PermissionDenied())
        with self.assertRaisesMessage(ToolError, "Not found: gone"):
            self.run_raising(ObjectDoesNotExist("gone"))
        with self.assertRaisesMessage(ToolError, "Invalid input: a; b"):
            self.run_raising(ValidationError(["a", "b"]))
        with self.assertRaisesMessage(ToolError, "Invalid input: bad"):
            self.run_raising(ValueError("bad"))

    def test_int_arg_default_for_null(self):
        self.assertEqual(guard.int_arg({"limit": None}, "limit", default=5, low=1, high=9), 5)


class SerializeTests(TestCase):
    def setUp(self):
        self.request = build_admin_request(SimpleNamespace(user=make_admin(), client_ip=None), method="GET")

    def test_safe_m2m_fields_and_pk_lists(self):
        names = {field.name for field in fields.safe_m2m_fields(EmailCampaign)}
        self.assertEqual(names, {"selected_members", "exclude_members"})
        self.assertEqual(fields.safe_m2m_fields(Member), [])
        member = Member.objects.create_user(email="x@example.com", password="pw-Member-123!")
        with mock.patch.object(serialize, "safe_m2m_fields", return_value=[Member._meta.get_field("groups")]):
            self.assertEqual(serialize.m2m_data(member), {"groups": []})

    def test_admin_url_without_admin_route(self):
        with mock.patch.object(serialize, "reverse", side_effect=serialize.NoReverseMatch):
            self.assertIsNone(serialize.admin_url(make_semester()))

    def test_inlines_skip_denied_and_unlinked_children(self):
        semester = make_semester()
        model_admin = admin.site._registry[Semester]
        with mock.patch.object(serialize, "is_exposed_target", return_value=False):
            self.assertEqual(serialize.inline_data(model_admin, self.request, semester), [])
        with mock.patch.object(serialize, "_get_foreign_key", side_effect=ValueError):
            self.assertEqual(serialize.inline_data(model_admin, self.request, semester), [])

    def test_admin_parts_edge_cases(self):
        model_admin = admin.site._registry[Semester]
        with mock.patch.object(model_admin, "get_search_fields", return_value=["^year", "password_hash"]):
            self.assertEqual(admin_parts.search_fields(Semester, model_admin, self.request), ["^year"])
        filters = [("year", admin.FieldListFilter), "nope", admin.SimpleListFilter, "label"]
        with mock.patch.object(model_admin, "get_list_filter", return_value=filters):
            described = admin_parts.list_filters(Semester, model_admin, self.request)
        self.assertEqual(described, [{"field": "year"}, {"field": "label"}])
        with mock.patch.object(admin_parts, "is_exposed_target", return_value=False):
            self.assertEqual(admin_parts.inlines(model_admin, self.request), [])
        self.assertEqual(admin_parts.action_description(Semester, "Do %(nope)s"), "Do %(nope)s")
        self.assertEqual(admin_parts.list_display(Semester, model_admin, self.request)[0], "label")
        with mock.patch.object(model_admin, "get_list_display", return_value=[str.upper, "year"]):
            self.assertEqual(admin_parts.list_display(Semester, model_admin, self.request), ["upper", "year"])


class FormFieldTests(TestCase):
    def test_choices_optgroups_truncation_and_initials(self):
        grouped = forms.ChoiceField(choices=[("", "---"), ("Group", [("a", "A"), ("b", "B")]), ("c", "C")])
        self.assertEqual(
            [c["value"] for c in form_fields.describe_form_field("g", grouped)["choices"]], ["a", "b", "c"]
        )
        many = forms.ChoiceField(choices=[(i, str(i)) for i in range(150)])
        entry = form_fields.describe_form_field("m", many)
        self.assertEqual((len(entry["choices"]), entry["choices_truncated"]), (100, 150))
        self.assertEqual(form_fields.describe_form_field("t", forms.CharField(initial=object))["format"], "text")
        self.assertEqual(form_fields.describe_form_field("o", forms.CharField(initial="x"))["initial"], "x")
        self.assertEqual(form_fields.describe_form_field("s", forms.CharField(initial={1, 2}))["initial"], "{1, 2}")
