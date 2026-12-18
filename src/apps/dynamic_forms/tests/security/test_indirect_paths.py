"""Indirect paths to form data stay closed: the assistant's generic record tools, its custom-query allowlist (which
bypasses the safe-ORM denylist) and the CLI catalogue never expose dynamic forms."""

from contextlib import contextmanager

from django.apps import apps
from django.core.cache import cache
from django.test import TestCase

from apps.cli_admin.views.models import _is_cli_denied
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.helpers import make_admin, make_published_form
from apps.system_intelligence.models import ChatConversation
from apps.system_intelligence.services import actions
from apps.system_intelligence.services.query_tools.tool_modules.custom.allowlist import MODEL_MAP
from apps.system_intelligence.services.query_tools.tool_modules.custom.query import run_custom_query


@contextmanager
def acting_as(user):
    conversation = ChatConversation.objects.create(created_by=user)
    tokens = actions.set_action_context(str(conversation.pk), str(user.pk))
    try:
        yield conversation
    finally:
        actions.reset_action_context(tokens)


class IndirectPathTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        form, version = make_published_form(owner=self.admin)
        self.response = DynamicFormResponse.objects.create(form=form, version=version, status="submitted", number=1)

    def test_the_custom_query_allowlist_has_no_form_model(self):
        self.assertFalse([name for name, (app_label, _) in MODEL_MAP.items() if app_label == "dynamic_forms"])
        result = run_custom_query({"model": "DynamicFormResponse"})
        self.assertIn("Unknown model", str(result))

    def test_the_assistant_record_tools_refuse_every_form_model(self):
        with acting_as(self.admin):
            self.assertNotIn("dynamic_forms", actions.list_database_models())
            with self.assertRaisesMessage(actions.ActionRequestError, "Read access is not allowed"):
                actions.get_record("dynamic_forms", "dynamicformresponse", str(self.response.pk))
            with self.assertRaisesMessage(actions.ActionRequestError, "Read access is not allowed"):
                actions.search_records("dynamic_forms", "dynamicformresponse")
            with self.assertRaisesMessage(actions.ActionRequestError, "Read access is not allowed"):
                actions.get_model_schema("dynamic_forms", "dynamicformupload")

    def test_the_cli_catalogue_hides_every_form_model(self):
        for model in apps.get_app_config("dynamic_forms").get_models():
            for write in (False, True):
                with self.subTest(model=model._meta.label, write=write):
                    self.assertTrue(_is_cli_denied(model, write=write))
