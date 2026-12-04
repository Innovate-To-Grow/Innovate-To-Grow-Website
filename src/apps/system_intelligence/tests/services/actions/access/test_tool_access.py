"""``authorize_tool``: who may call which assistant tool, and how a chat records the apps its tools touched."""

from unittest.mock import patch

from django.apps import apps
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.test import TestCase

from apps.event.tests.helpers import make_admin, make_member
from apps.system_intelligence.models import ChatConversation
from apps.system_intelligence.services import actions
from apps.system_intelligence.services.actions.engine.tool_access import TOOL_DENIED, authorize_tool


class AuthorizeToolTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.conversation = ChatConversation.objects.create(created_by=self.admin)

    def use_conversation(self, conversation, user):
        tokens = actions.set_action_context(str(conversation.pk), str(user.pk))
        self.addCleanup(actions.reset_action_context, tokens)

    def assertDenied(self, name, params, user=None):
        with self.assertRaisesMessage(PermissionDenied, TOOL_DENIED):
            authorize_tool(name, params, user=user or self.admin)

    def recorded(self):
        self.conversation.refresh_from_db()
        return self.conversation.required_tool_apps

    def test_admin_without_chat_context_is_allowed_and_nothing_is_recorded(self):
        self.assertIsNone(authorize_tool("search_events", {}, user=self.admin))
        self.assertEqual(self.recorded(), [])

    def test_no_actor_or_non_admin_actor_is_denied(self):
        with self.assertRaisesMessage(PermissionDenied, TOOL_DENIED):
            authorize_tool("search_events", {})
        self.assertDenied("search_events", {}, user=make_member(email="member@example.com"))

    def test_actor_is_reloaded_so_a_demoted_admin_is_denied(self):
        type(self.admin).objects.filter(pk=self.admin.pk).update(is_staff=False, is_superuser=False)
        self.assertDenied("search_events", {})

    def test_non_dict_params_are_denied(self):
        self.assertDenied("search_events", ["not", "a", "dict"])

    def test_unknown_tool_is_denied(self):
        self.assertDenied("drop_database", {})

    def test_model_tool_needs_string_labels_of_a_real_model(self):
        self.assertDenied("get_record", {"app_label": 1, "model_name": "Event"})
        self.assertDenied("get_record", {"app_label": "event"})
        self.assertDenied("get_record", {"app_label": "event", "model_name": "Nope"})

    def test_model_tool_records_the_model_app_with_whitespace_trimmed(self):
        self.use_conversation(self.conversation, self.admin)
        authorize_tool("get_record", {"app_label": " event ", "model_name": " Event "}, user=self.admin)
        self.assertEqual(self.recorded(), ["event"])

    def test_custom_query_maps_allowlisted_model_to_its_app(self):
        self.use_conversation(self.conversation, self.admin)
        authorize_tool("run_custom_query", {"model": "Project"}, user=self.admin)
        self.assertEqual(self.recorded(), ["projects"])

    def test_custom_query_on_non_allowlisted_model_is_denied(self):
        self.use_conversation(self.conversation, self.admin)
        self.assertDenied("run_custom_query", {"model": "SystemIntelligenceConfig"})
        self.assertDenied("run_custom_query", {"model": ["Member"]})
        self.assertDenied("run_custom_query", {})
        self.assertEqual(self.recorded(), [])

    def test_list_database_models_records_every_app(self):
        self.use_conversation(self.conversation, self.admin)
        authorize_tool("list_database_models", {}, user=self.admin)
        self.assertEqual(self.recorded(), sorted(config.label for config in apps.get_app_configs()))

    def test_grants_accumulate_sorted_and_repeat_use_does_not_rewrite(self):
        self.use_conversation(self.conversation, self.admin)
        authorize_tool("search_projects", {}, user=self.admin)
        authorize_tool("get_member_detail", {}, user=self.admin)
        self.assertEqual(self.recorded(), ["authn", "cms", "event", "mail", "projects"])
        with patch.object(ChatConversation, "save") as save:
            authorize_tool("search_events", {}, user=self.admin)
        save.assert_not_called()
        self.assertEqual(self.recorded(), ["authn", "cms", "event", "mail", "projects"])

    def test_someone_elses_conversation_is_denied(self):
        other_admin = make_admin(email="other-admin@example.com")
        foreign = ChatConversation.objects.create(created_by=other_admin)
        self.use_conversation(foreign, self.admin)
        self.assertDenied("search_events", {})
        foreign.refresh_from_db()
        self.assertEqual(foreign.required_tool_apps, [])

    def test_historical_read_only_conversation_is_denied(self):
        ChatConversation.objects.filter(pk=self.conversation.pk).update(required_tool_apps=None)
        self.use_conversation(self.conversation, self.admin)
        self.assertDenied("search_events", {})
        self.assertIsNone(self.recorded())

    def test_missing_conversation_is_denied(self):
        conversation = ChatConversation.objects.create(created_by=self.admin)
        self.use_conversation(conversation, self.admin)
        conversation.delete()
        self.assertDenied("search_events", {})
