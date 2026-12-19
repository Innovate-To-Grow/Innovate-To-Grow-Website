"""record(): validated actions, PII-free actor labels and JSON-safe details that survive deletions."""

import uuid

from django.core.cache import cache
from django.test import TestCase

from apps.dynamic_forms.services.lifecycle import record
from apps.dynamic_forms.services.lifecycle.audit import actor_label
from apps.dynamic_forms.tests.helpers import make_admin, make_form


class AuditRecordTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin(email="admin.person@example.com", first_name="Ada", last_name="Lovelace")
        self.form = make_form()

    def test_a_record_snapshots_the_form_and_the_actor_without_email(self):
        target = uuid.uuid4()
        event = record("export_requested", actor=self.admin, form=self.form, target_ref=target, details={"rows": 3})
        self.assertEqual(event.form, self.form)
        self.assertEqual(event.form_ref, self.form.pk)
        self.assertEqual(event.target_ref, target)
        self.assertEqual(event.actor_label, f"Ada Lovelace ({str(self.admin.pk)[:8]})")
        self.assertNotIn("@", event.actor_label)
        self.assertEqual(event.details, {"rows": 3})

    def test_the_snapshots_outlive_the_form_and_the_actor(self):
        event = record("form_deleted", actor=self.admin, form=self.form)
        form_id = self.form.pk
        self.form.delete()
        self.admin.delete()
        event.refresh_from_db()
        self.assertIsNone(event.form_id)
        self.assertIsNone(event.actor_id)
        self.assertEqual(event.form_ref, form_id)
        self.assertTrue(event.actor_label.startswith("Ada Lovelace"))

    def test_details_are_made_json_safe(self):
        target = uuid.uuid4()
        event = record("form_updated", details={"ids": [target]})
        self.assertEqual(event.details, {"ids": [str(target)]})
        self.assertEqual(record("form_updated").details, {})

    def test_unknown_actions_and_non_dict_details_are_refused(self):
        with self.assertRaises(ValueError):
            record("form_exploded")
        with self.assertRaises(ValueError):
            record("form_updated", details=["x"])

    def test_actor_labels(self):
        nameless = make_admin(email="nameless@example.com")
        self.assertEqual(actor_label(nameless), f"Member {str(nameless.pk)[:8]}")
        self.assertEqual(actor_label(None), "Operator (management command)")
        long_name = make_admin(email="long@example.com", first_name="A" * 150, last_name="B" * 150)
        self.assertEqual(len(actor_label(long_name)), 200)
