from django.test import SimpleTestCase

from apps.mcp_server.models import McpChange
from apps.mcp_server.services.audit.conflicts import changed_fields
from apps.mcp_server.services.audit.display import (
    HIDDEN,
    describe_change,
    is_secret,
    pretty_json,
    redact,
    rollback_plan,
    show,
)
from apps.projects.models import Semester


def _record(pk, **fields):
    return {"model": "authn.member", "pk": pk, "fields": fields}


class RedactionTest(SimpleTestCase):
    def test_secret_looking_names_are_secret(self):
        for name in ("password", "api_key", "client_secret", "token_hash", "is_staff", "groups"):
            with self.subTest(name=name):
                self.assertTrue(is_secret(name))
        self.assertFalse(is_secret("first_name"))

    def test_redact_hides_values_at_any_depth(self):
        value = {"name": "x", "nested": [{"password": "p", "keep": 1}], "api_key": "k"}
        self.assertEqual(redact(value), {"name": "x", "nested": [{"password": HIDDEN, "keep": 1}], "api_key": HIDDEN})
        self.assertNotIn('"p"', pretty_json(value))

    def test_show_formats_and_truncates(self):
        self.assertEqual(show(None), "—")
        self.assertEqual(show("text"), "text")
        self.assertEqual(show([1, 2]), "[1, 2]")
        self.assertTrue(show("x" * 400).endswith("…"))
        self.assertEqual(len(show("x" * 400)), 301)


class DescribeChangeTest(SimpleTestCase):
    def test_an_update_lists_only_changed_fields_with_secrets_hidden(self):
        change = McpChange(
            object_pk="1",
            object_repr="Ada",
            before=[_record("1", first_name="Ada", password="old-hash", email="a@x")],
            after=[_record("1", first_name="Ada L.", password="new-hash", email="a@x")],
        )

        rows = describe_change(change)

        self.assertEqual(rows[0]["action"], "updated")
        fields = {field["name"]: field for field in rows[0]["fields"]}
        self.assertEqual(set(fields), {"first_name", "password"})
        self.assertEqual((fields["first_name"]["before"], fields["first_name"]["after"]), ("Ada", "Ada L."))
        self.assertEqual((fields["password"]["before"], fields["password"]["after"]), (HIDDEN, HIDDEN))
        self.assertNotIn("hash", str(rows))

    def test_creates_and_deletes_show_one_side(self):
        change = McpChange(
            object_pk="1",
            object_repr="Ada",
            before=[_record("2", first_name="Gone", password="h")],
            after=[_record("1", first_name="New")],
        )

        created, deleted = describe_change(change)

        self.assertEqual((created["action"], created["fields"][0]["before"]), ("created", ""))
        self.assertEqual(deleted["action"], "deleted")
        self.assertEqual(
            {field["name"]: field["after"] for field in deleted["fields"]}, {"first_name": "", "password": ""}
        )
        self.assertEqual(
            rollback_plan([change]),
            [
                {"model": "authn.member", "pk": "1", "undo": "remove", "object": "Ada"},
                {"model": "authn.member", "pk": "2", "undo": "recreate", "object": ""},
            ],
        )


class ChangedFieldsTest(SimpleTestCase):
    def test_timestamps_are_ignored_and_other_fields_compared(self):
        row = Semester(year=2024, season=2, label="2024-2 Fall")
        row.pk = "00000000-0000-0000-0000-000000000001"
        record = {"model": "projects.semester", "pk": str(row.pk), "fields": {"year": 2024, "season": 2}}
        record["fields"].update(label="2024-2 Fall", is_published=False, updated_at="2000-01-01T00:00:00Z")

        self.assertEqual(changed_fields(record, row), [])
        record["fields"]["year"] = 2020
        self.assertEqual(changed_fields(record, row), ["year"])
