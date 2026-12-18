import io

from django.core.management import call_command
from django.test import TestCase

from apps.authn.models import ContactEmail
from apps.cms.models import CMSPage
from apps.core.management.operations.e2e_dynamic_forms import E2E_CONFIRMATION, E2E_FORM_SLUG, e2e_form_items
from apps.dynamic_forms.access import form_capabilities
from apps.dynamic_forms.constants import CAPABILITIES, LifecycleState
from apps.dynamic_forms.models import DynamicForm, DynamicFormAuditEvent, DynamicFormVersion
from apps.dynamic_forms.services.cms_link.placements import resolve_placement
from apps.dynamic_forms.services.lifecycle import close, effective_status, publish, save_draft

OPTIONS = {
    "email": "admin-e2e-test@example.com",
    "password": "safe-test-password",
    "nonstaff_email": "nonstaff-e2e-test@example.com",
    "action_email": "action-e2e-test@example.com",
}


class SeedAdminE2EDynamicFormTests(TestCase):
    def seed(self):
        call_command("seed_admin_e2e", "--yes", stdout=io.StringIO(), **OPTIONS)
        return DynamicForm.objects.get(slug=E2E_FORM_SLUG)

    def admin(self):
        return ContactEmail.objects.get(email_address=OPTIONS["email"]).member

    def test_seeds_a_published_public_form_placed_on_two_pages(self):
        form = self.seed()

        self.assertEqual(form.title, "E2E Project Proposal")
        self.assertEqual(form.access_mode, "public")
        self.assertEqual(effective_status(form).status, "open")
        version = form.published_version
        self.assertEqual(version.number, 1)
        self.assertEqual(
            [(item["id"], item["type"]) for item in version.schema["items"]],
            [
                ("q_title", "short_text"),
                ("q_summary", "paragraph"),
                ("q_contact", "email"),
                ("q_track", "single_choice"),
                ("q_proposal", "file_upload"),
                ("q_consent", "consent"),
            ],
        )
        self.assertTrue(version.schema["items"][0]["required"])
        self.assertEqual(version.schema["items"][4]["config"]["allowed_types"], ["pdf", "docx"])
        self.assertEqual(version.schema["items"][4]["config"]["max_files"], 1)
        self.assertEqual(version.settings["confirmation"]["message"], E2E_CONFIRMATION)
        self.assertEqual(form_capabilities(self.admin(), form), frozenset(CAPABILITIES))

        page_a = CMSPage.objects.get(route="/e2e-forms-a")
        page_b = CMSPage.objects.get(route="/e2e-forms-b")
        self.assertEqual((page_a.status, page_b.status), ("published", "published"))
        self.assertEqual(list(page_a.blocks.values_list("block_type", "sort_order")), [("dynamic_form", 0)])
        self.assertEqual(
            list(page_b.blocks.values_list("block_type", "sort_order")), [("dynamic_form", 0), ("dynamic_form", 1)]
        )
        for route, sort_order in (("/e2e-forms-a", 0), ("/e2e-forms-b", 0), ("/e2e-forms-b", 1)):
            placement = resolve_placement(form, {"kind": "page", "route": route, "sort_order": sort_order})
            self.assertIsNotNone(placement, (route, sort_order))

    def test_second_run_changes_nothing(self):
        form = self.seed()
        revision, events = form.draft_revision, DynamicFormAuditEvent.objects.count()

        form = self.seed()

        self.assertEqual(form.draft_revision, revision)
        self.assertEqual(DynamicFormVersion.objects.filter(form=form).count(), 1)
        self.assertEqual(DynamicFormAuditEvent.objects.count(), events)
        self.assertEqual(CMSPage.objects.filter(route__startswith="/e2e-forms-").count(), 2)

    def test_restores_the_seed_design_after_an_e2e_run_changed_and_closed_the_form(self):
        form = self.seed()
        admin = self.admin()
        extra = {**e2e_form_items()[0], "id": "q_extra", "label": "Added in the browser", "required": False}
        form = save_draft(
            form,
            items=[extra, *form.draft_schema["items"]],
            settings=form.draft_settings,
            expected_revision=form.draft_revision,
            actor=admin,
        )
        publish(form, admin, expected_revision=None)
        close(form, admin)
        CMSPage.objects.get(route="/e2e-forms-b").blocks.filter(sort_order=1).update(data={"form_slug": "other"})

        form = self.seed()

        self.assertEqual(form.lifecycle_state, LifecycleState.PUBLISHED)
        self.assertEqual(form.published_version.number, 3)
        self.assertNotIn("q_extra", [item["id"] for item in form.published_version.schema["items"]])
        block = CMSPage.objects.get(route="/e2e-forms-b").blocks.get(sort_order=1)
        self.assertEqual(block.data["form_slug"], E2E_FORM_SLUG)
