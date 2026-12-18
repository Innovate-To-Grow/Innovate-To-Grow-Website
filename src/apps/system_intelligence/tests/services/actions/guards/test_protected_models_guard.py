"""The assistant's record tools still refuse every protected table, and the retired CLI tables are out of reach.

Every model the shared safe-ORM denylists name is refused by a proposed record write; the read-only ones can still be
read. The CLI admin app now defines no models: its sign-in codes and tokens were dropped and its audit log is kept as
an archived table no model maps, so the assistant can neither list, read nor write them, and a write stored for one
before the retirement fails at approval.
"""

import json

from django.apps import apps
from django.core.cache import cache
from django.test import TestCase

from apps.core.services.db_tools.safe_orm import DENIED_MODEL_LABELS, DENIED_WRITE_MODEL_LABELS
from apps.event.tests.helpers import make_admin
from apps.system_intelligence.models import ChatConversation, SystemIntelligenceActionRequest
from apps.system_intelligence.services import actions

from .test_authn_write_guard import acting_as

Action = SystemIntelligenceActionRequest
RETIRED_CLI_MODELS = ("CliAccessToken", "CliAuthorizationCode", "CliAuditLog")


def installed(labels):
    return [apps.get_model(label) for label in sorted(labels)]


class ProtectedModelsGuardTests(TestCase):
    # noinspection PyPep8Naming,PyAttributeOutsideInit
    def setUp(self):
        cache.clear()
        self.admin = make_admin(email="admin@example.com")

    def test_every_denied_model_refuses_a_proposed_write(self):
        models = installed(DENIED_MODEL_LABELS | DENIED_WRITE_MODEL_LABELS)
        self.assertGreater(len(models), 50)
        with acting_as(self.admin):
            for model in models:
                with self.subTest(model=model._meta.label), self.assertRaises(actions.ActionRequestError) as error:
                    actions.propose_db_create(model._meta.app_label, model.__name__, {"id": "x"})
                self.assertEqual(str(error.exception), f"Write access is not allowed for {model._meta.label}.")
        self.assertFalse(Action.objects.exists())

    def test_fully_denied_models_cannot_be_read_and_read_only_models_can(self):
        with acting_as(self.admin):
            # The listing may be truncated, so it is searched as text: a denied model must not appear in it.
            listed = actions.list_database_models()
            for model in installed(DENIED_MODEL_LABELS):
                with self.subTest(model=model._meta.label), self.assertRaises(actions.ActionRequestError):
                    actions.get_model_schema(model._meta.app_label, model.__name__)
                self.assertNotIn(f'"label": "{model._meta.label}"', listed)
            for model in installed(DENIED_WRITE_MODEL_LABELS):
                with self.subTest(model=model._meta.label):
                    schema = json.loads(actions.get_model_schema(model._meta.app_label, model.__name__))
                    self.assertEqual(schema["writable_fields"], [])
                    self.assertTrue(schema["readable_fields"])


class RetiredCliTablesTests(TestCase):
    # noinspection PyPep8Naming,PyAttributeOutsideInit
    def setUp(self):
        cache.clear()
        self.admin = make_admin(email="admin@example.com")

    def test_the_cli_app_defines_no_models(self):
        self.assertEqual(list(apps.get_app_config("cli_admin").get_models(include_auto_created=True)), [])
        self.assertFalse({label for label in DENIED_MODEL_LABELS | DENIED_WRITE_MODEL_LABELS if "cli_admin" in label})

    def test_the_assistant_cannot_list_read_or_write_them(self):
        with acting_as(self.admin):
            listed = actions.list_database_models()
            for model_name in RETIRED_CLI_MODELS:
                unknown = f"Unknown model 'cli_admin.{model_name}'."
                with self.subTest(model=model_name):
                    with self.assertRaisesMessage(actions.ActionRequestError, unknown):
                        actions.get_record("cli_admin", model_name, "00000000-0000-0000-0000-000000000000")
                    with self.assertRaisesMessage(actions.ActionRequestError, unknown):
                        actions.search_records("cli_admin", model_name)
                    with self.assertRaisesMessage(actions.ActionRequestError, unknown):
                        actions.propose_db_create("cli_admin", model_name, {"action": "update"})
        self.assertIn('"app_label": "cms"', listed)
        self.assertNotIn('"app_label": "cli_admin"', listed)

    def test_a_write_stored_before_the_retirement_fails_at_approval(self):
        action = Action.objects.create(
            conversation=ChatConversation.objects.create(created_by=self.admin),
            created_by=self.admin,
            action_type=Action.ACTION_DB_DELETE,
            target_app_label="cli_admin",
            target_model="CliAuditLog",
            target_pk="00000000-0000-0000-0000-000000000000",
            payload={},
        )

        with (
            self.assertLogs("apps.system_intelligence.services.actions.approval", "ERROR"),
            self.assertRaisesMessage(actions.ActionRequestError, "Unknown model 'cli_admin.CliAuditLog'."),
        ):
            actions.approve_action_request(action.pk, self.admin)

        action.refresh_from_db()
        self.assertEqual(action.status, Action.STATUS_FAILED)
