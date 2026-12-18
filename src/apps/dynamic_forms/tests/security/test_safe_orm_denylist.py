"""The shared safe-ORM denylist keeps dynamic forms (answers, files, exports, grants, audit) and account step-up
grants away from the assistant and the CLI, read and write. The whole app label is denied, so a model added later
is covered too; step-up grants are listed by label in authn, an app the assistant can otherwise read."""

from unittest.mock import patch

from django.apps import apps
from django.test import SimpleTestCase, tag

from apps.cli_admin.services.resolve import resolve_cli_model
from apps.core.services.db_tools.safe_orm import (
    DENIED_MODEL_LABELS,
    DENIED_READ_APP_LABELS,
    DENIED_WRITE_APP_LABELS,
    ActionRequestError,
    is_model_denied,
    resolve_model,
)
from apps.dynamic_forms.models import DynamicFormResponse

SAFETY = "apps.core.services.db_tools.safe_orm.safety"
STEP_UP_LABEL = "authn.accountstepupgrant"


@tag("safe_orm")
class DynamicFormsDenylistTest(SimpleTestCase):
    def test_the_app_label_is_denied_for_reads_and_writes(self):
        self.assertIn("dynamic_forms", DENIED_READ_APP_LABELS)
        self.assertIn("dynamic_forms", DENIED_WRITE_APP_LABELS)

    def test_every_model_and_every_table_django_creates_is_refused(self):
        models = list(apps.get_app_config("dynamic_forms").get_models(include_auto_created=True))
        self.assertGreaterEqual(len(models), 8)
        for model in models:
            for write, access in ((False, "Read"), (True, "Write")):
                with self.subTest(model=model._meta.label, write=write):
                    self.assertTrue(is_model_denied(model, write=write))
                    with self.assertRaises(ActionRequestError) as error:
                        resolve_model("dynamic_forms", model._meta.model_name, write=write)
                    self.assertEqual(str(error.exception), f"{access} access is not allowed for {model._meta.label}.")

    def test_the_cli_refuses_them_too(self):
        for model in apps.get_app_config("dynamic_forms").get_models():
            for write in (False, True):
                with self.subTest(model=model._meta.label, write=write), self.assertRaises(ActionRequestError):
                    resolve_cli_model("dynamic_forms", model._meta.model_name, write=write)

    def test_only_the_app_entry_blocks_them(self):
        readable = frozenset({"admin", "contenttypes", "sessions"})
        with (
            patch(f"{SAFETY}.DENIED_READ_APP_LABELS", readable),
            patch(f"{SAFETY}.DENIED_WRITE_APP_LABELS", readable | {"auth"}),
        ):
            self.assertFalse(is_model_denied(DynamicFormResponse, write=False))


@tag("safe_orm")
class AccountStepUpGrantDenylistTest(SimpleTestCase):
    def test_listed_explicitly(self):
        self.assertIn(STEP_UP_LABEL, DENIED_MODEL_LABELS)

    def test_resolve_model_refuses_read_and_write(self):
        model = apps.get_model(STEP_UP_LABEL)
        for write, access in ((False, "Read"), (True, "Write")):
            with self.subTest(write=write):
                self.assertTrue(is_model_denied(model, write=write))
                with self.assertRaises(ActionRequestError) as error:
                    resolve_model("authn", model._meta.model_name, write=write)
                self.assertEqual(str(error.exception), f"{access} access is not allowed for {model._meta.label}.")
                with self.assertRaises(ActionRequestError):
                    resolve_cli_model("authn", model._meta.model_name, write=write)
        with patch(f"{SAFETY}.DENIED_MODEL_LABELS", frozenset()):
            self.assertFalse(is_model_denied(model, write=False))
