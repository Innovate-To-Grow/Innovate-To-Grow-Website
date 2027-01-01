"""The CMS page editor's JSON endpoints: picker options (same entries as the editor context) and the draft preview
definition (DESIGN 5.1 shape, status "open", never private data)."""

from django.urls import reverse

from apps.dynamic_forms.services.cms_link.blocks import picker_options
from apps.dynamic_forms.services.lifecycle import save_draft
from apps.dynamic_forms.tests.helpers import make_form, make_published_form, question, sample_items

from ..support import AdminCase, admin_user, form_url, grant

DEFINITION_KEYS = {
    "id",
    "slug",
    "title",
    "description",
    "status",
    "status_reason",
    "opens_at",
    "closes_at",
    "closed_message",
    "access",
    "version",
    "items",
    "settings",
    "standalone_url",
    "live_url",
}


class PickerOptionsTests(AdminCase):
    def test_same_entries_as_the_editor_context(self):
        form, _version = make_published_form(owner=self.owner, title="Alpha")
        make_form(owner=self.owner, title="Beta")
        response = self.client.get(form_url("picker_options"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("private", response["Cache-Control"])
        self.assertIn("no-store", response["Cache-Control"])
        payload = response.json()
        self.assertEqual(payload["forms"], picker_options(response.wsgi_request))
        entry = next(row for row in payload["forms"] if row["slug"] == form.slug)
        self.assertTrue(entry["responses_url"])

    def test_responses_link_only_with_view_responses(self):
        form = make_form(owner=self.owner)
        other = admin_user("Uma")
        self.login(other)
        entry = self.client.get(form_url("picker_options")).json()["forms"][0]
        self.assertIsNone(entry["responses_url"])
        grant(form, other, "view_responses")
        entry = self.client.get(form_url("picker_options")).json()["forms"][0]
        self.assertTrue(entry["responses_url"])

    def test_url_name_matches_the_editor_fallback(self):
        self.assertEqual(form_url("picker_options"), "/admin/dynamic_forms/dynamicform/picker-options/")
        self.assertEqual(form_url("preview_definition"), "/admin/dynamic_forms/dynamicform/preview-definition/")
        self.assertEqual(self.client.post(form_url("picker_options")).status_code, 405)


class PreviewDefinitionTests(AdminCase):
    def test_returns_the_draft_as_an_open_definition(self):
        form, _version = make_published_form(owner=self.owner, closed_message="Closed for now")
        items = [*sample_items(), question("q_new")]
        settings = {"confirmation": {"type": "message", "message": "Thank you for your proposal!"}}
        save_draft(form, items=items, settings=settings, expected_revision=form.draft_revision, actor=self.owner)
        self.login(admin_user("Zoe"))
        response = self.client.get(f"{form_url('preview_definition')}?slug={form.slug}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        data = response.json()
        self.assertEqual(set(data), DEFINITION_KEYS)
        self.assertEqual((data["status"], data["status_reason"]), ("open", ""))
        self.assertEqual(data["version"], {"id": "preview", "number": 0})
        self.assertEqual(data["items"][-1]["id"], "q_new")
        self.assertEqual(data["closed_message"], "Closed for now")
        self.assertEqual(data["settings"]["submission_limit_mode"], "multiple")
        self.assertEqual(data["settings"]["confirmation_message"], "Thank you for your proposal!")
        self.assertIsNone(data["standalone_url"])

    def test_restricted_domains_and_login(self):
        form = make_form(owner=self.owner, access_mode="restricted", allowed_email_domains=["ucmerced.edu"])
        data = self.client.get(f"{form_url('preview_definition')}?slug={form.slug}").json()
        self.assertEqual(
            data["access"], {"mode": "restricted", "requires_login": True, "allowed_email_domains": ["ucmerced.edu"]}
        )

    def test_unknown_or_missing_slug_is_404(self):
        for query in ("?slug=nope", "", "?slug=%3Cscript%3E"):
            with self.subTest(query=query):
                response = self.client.get(f"{form_url('preview_definition')}{query}")
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json()["code"], "not_found")

    def test_reverse_name_used_by_the_cms_block(self):
        self.assertTrue(reverse("admin:dynamic_forms_dynamicform_preview_definition"))
