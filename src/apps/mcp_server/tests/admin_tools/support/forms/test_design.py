import json

from apps.dynamic_forms.models import DynamicForm, DynamicFormAuditEvent
from apps.dynamic_forms.tests.admin.support.factories import admin_user, grant, respond
from apps.dynamic_forms.tests.helpers import make_form, make_published_form, sample_items

from ..workflows import EXECUTE, WorkflowTests, args, file

CHANGE = "dynamic_forms.DynamicForm.change"


class DesignTests(WorkflowTests):
    def test_make_new_form_then_edit_and_publish_versioned_draft(self):
        created = self.apply(
            "dynamic_forms.DynamicForm.add",
            values={"title": "Exhibitors", "slug": "exhibitors", "access_mode": "public"},
        )
        pk = created["pk"]
        form = DynamicForm.objects.get(pk=pk)
        self.assertEqual(form.owner, self.admin)
        design = self.inspect("forms.design", pk=pk)
        self.assertIn("Exhibitors", str(design))
        revision = design["draft_revision"]
        self.apply(CHANGE, pk=pk, values={"title": "New title"}, items=sample_items(), draft_revision=revision)
        form.refresh_from_db()
        self.assertEqual(form.title, "New title")
        self.assertGreater(form.draft_revision, revision)
        self.assertIn("q_title", str(self.inspect("forms.design", pk=pk)))
        self.assertIn("Someone else", self.refused(CHANGE, pk=pk, draft_revision=revision, values={"title": "Stale"}))
        self.assertIn("changed", self.refused("forms.publish", pk=pk, draft_revision=revision))
        self.apply("forms.publish", pk=pk, draft_revision=form.draft_revision)
        form.refresh_from_db()
        self.assertEqual(form.lifecycle_state, "published")
        self.assertIn("exhibitors", str(self.inspect("forms.picker")))
        self.assertIn("closed", self.refused("forms.reopen", pk=pk))
        for operation, expected in (
            ("close", "closed"),
            ("reopen", "published"),
            ("archive", "archived"),
            ("unarchive", "closed"),
        ):
            self.apply(f"forms.{operation}", pk=pk)
            form.refresh_from_db()
            self.assertEqual(form.lifecycle_state, expected)
        self.assertTrue(DynamicFormAuditEvent.objects.filter(actor=self.admin, action="form_published").exists())

    def test_form_access_same_last_manager_check_as_admin(self):
        pk = str(make_form(owner=self.admin).pk)
        target = str(admin_user().pk)
        own = str(self.admin.pk)
        self.assertIn("At least one", self.refused("forms.access", pk=pk, member_id=own, capabilities=[]))
        self.assertIn("Choose at least", self.refused("forms.access", pk=pk, member_id=target, capabilities=[]))
        for caps in (["edit"], ["publish"], []):
            self.assertTrue(self.apply("forms.access", pk=pk, member_id=target, capabilities=caps)["changed"])
            actual = self.inspect("forms.grants", pk=pk)["grants"]
            self.assertEqual([g["capabilities"] for g in actual if g["member_id"] == target], [caps] if caps else [])
        self.assertTrue(self.apply("forms.delete", pk=pk)["deleted"])
        self.assertFalse(DynamicForm.objects.filter(pk=pk).exists())

    def test_other_admin_can_read_or_duplicate_design_but_cannot_manage_its_grants(self):
        form = make_form(owner=admin_user())
        pk = str(form.pk)
        self.assertIn("q_title", str(self.inspect("forms.design", pk=pk)))

        def names():
            return {
                row["operation"]
                for row in self.ok("list_admin_capabilities", {"model": "dynamic_forms.DynamicForm", "pk": pk})[
                    "operations"
                ]
            }

        self.assertTrue({"forms.grants", "forms.publish", "forms.delete"}.isdisjoint(names()))
        self.fails("describe_admin_capability", {"operation": "forms.publish", "pk": pk})
        copy_id = self.apply("forms.duplicate", pk=pk)["pk"]
        self.assertEqual(DynamicForm.objects.get(pk=copy_id).owner, self.admin)
        self.refused("forms.delete", pk=pk)
        self.refused("forms.publish", pk=pk, draft_revision=form.draft_revision)
        self.refused(CHANGE, pk=pk, values={"title": "Other"}, draft_revision=form.draft_revision)
        grant(form, self.admin, "publish")
        self.assertIn("forms.publish", names())
        self.assertNotIn("forms.access", names())
        self.assertIn(
            "cannot edit", self.refused(CHANGE, pk=pk, values={}, draft_revision=form.draft_revision, items=[])
        )
        self.assertIn(
            "not editable", self.refused(CHANGE, pk=pk, values={"title": "Other"}, draft_revision=form.draft_revision)
        )
        self.apply(CHANGE, pk=pk, values={"max_responses": 40}, draft_revision=form.draft_revision)
        form.refresh_from_db()
        self.assertEqual(form.max_responses, 40)

    def test_copy_roundtrip_and_malformed_design(self):
        form = make_form(owner=self.admin)
        design = self.inspect("forms.design", pk=str(form.pk))["design"]
        data = file("copy.json", json.dumps(design).encode())
        created = self.apply("forms.import", file=data, slug="imported")
        self.assertEqual(DynamicForm.objects.get(pk=created["pk"]).slug, "imported")
        self.refused("forms.import", file=file("bad.json", b"bad"))
        self.approved_fails(EXECUTE, args("forms.import", file=file("bad.json", b'{"title":"Bad"}')))

    def test_refuse_invalid_publication_and_delete_with_submissions(self):
        form, version = make_published_form(owner=self.admin)
        respond(form, version)
        self.assertIn("response", self.refused("forms.delete", pk=str(form.pk)))
        empty = make_form(owner=self.admin, items=[])
        self.approved_fails(EXECUTE, args("forms.publish", pk=str(empty.pk), draft_revision=empty.draft_revision))
