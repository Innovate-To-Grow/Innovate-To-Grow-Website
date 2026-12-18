"""The builder page follows the builder's template contract: tabs and panels, the hidden draft fields, the config
object before the scripts, the scripts in their required order, and the Responses tab by capability."""

import re

from django.urls import reverse

from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.tests.helpers import make_form, make_published_form, question

from ..support import AdminCase, admin_user, builder_config, grant, respond

SCRIPT_ORDER = [
    "builder/util.js",
    "builder/ids.js",
    "builder/store.js",
    "builder/text-rules.js",
    "builder/validate.js",
    "builder-cards/fields.js",
    "builder-cards/config-inputs.js",
    "builder-cards/options.js",
    "builder-cards/default-input.js",
    "builder-cards/source.js",
    "builder-cards/editor.js",
    "builder-cards/readonly.js",
    "builder-cards/card.js",
    "builder-panels/summary.js",
    "builder-panels/palette.js",
    "builder-panels/list.js",
    "builder-panels/events.js",
    "builder-panels/reorder.js",
    "builder-panels/definition.js",
    "builder-panels/preview.js",
    "builder/dirty.js",
    "builder/tabs.js",
    "builder/boot.js",
]


def change_url(form):
    return reverse("admin:dynamic_forms_dynamicform_change", args=[form.pk])


class BuilderMarkupTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = make_published_form(owner=self.owner)

    def test_tabs_panels_and_hidden_draft_fields(self):
        page = self.client.get(change_url(self.form))
        html = page.content.decode()
        self.assertEqual(page.status_code, 200)
        self.assertEqual(re.findall(r'data-df-tab="(\w+)"', html), ["questions", "settings", "responses", "preview"])
        for panel in ("questions", "settings", "responses", "preview"):
            self.assertIn(f'data-df-panel="{panel}"', html)
        self.assertIn('id="dynamic-form-builder"', html)
        self.assertIn('id="dynamic-form-builder-preview"', html)
        self.assertIn('<textarea name="draft_schema" id="id_draft_schema" hidden>', html)
        self.assertIn('<textarea name="draft_settings" id="id_draft_settings" hidden>', html)
        self.assertIn(f'name="draft_revision" id="id_draft_revision" value="{self.form.draft_revision}"', html)
        self.assertNotIn('id="df-builder-detached-controls"', html)
        self.assertIn("dynamic_forms/css/builder/builder.css?v=2", html)
        # Everything sits inside the admin form; the Django fieldsets are in the Settings panel.
        start = html.index('id="dynamicform_form"')
        form_html = html[start : html.index("</form>", start)]
        self.assertIn('id="id_draft_schema"', form_html)
        settings_panel = form_html[
            form_html.index('data-df-panel="settings"') : form_html.index('data-df-panel="responses"')
        ]
        self.assertIn('name="title"', settings_panel)
        self.assertIn('name="confirmation_type"', settings_panel)

    def test_config_comes_before_the_scripts_in_the_required_order(self):
        html = self.client.get(change_url(self.form)).content.decode()
        scripts = re.findall(r'<script src="/static/dynamic_forms/js/([\w/-]+\.js)\?v=\d+"></script>', html)
        self.assertIn("dynamic_forms/js/builder-cards/source.js?v=2", html)
        self.assertEqual(scripts, SCRIPT_ORDER)
        self.assertLess(html.index("window.DYNAMIC_FORM_BUILDER = "), html.index("builder/util.js"))
        self.assertRegex(html, r'<script nonce="[^"]*">window\.DYNAMIC_FORM_BUILDER = ')

    def test_config_keys(self):
        config = builder_config(self.client.get(change_url(self.form)))
        self.assertEqual(config["schemaTextareaId"], "id_draft_schema")
        self.assertEqual(config["settingsTextareaId"], "id_draft_settings")
        self.assertEqual(config["rootId"], "dynamic-form-builder")
        self.assertEqual(config["idPrefix"], "q_")
        self.assertFalse(config["readOnly"])
        self.assertEqual(config["errors"], {})
        self.assertNotIn("unsaved", config)
        self.assertIn("short_text", [entry["type"] for entry in config["fieldTypes"]])
        self.assertEqual(sorted(config["reservedIds"]), ["q_summary", "q_title", "q_track", "sec_intro"])
        preview = config["preview"]
        self.assertEqual(preview["path"], "/_block-preview")
        self.assertEqual((preview["formSlug"], preview["formId"]), (self.form.slug, str(self.form.pk)))
        self.assertEqual(preview["accessMode"], "public")
        self.assertIn("confirmation", preview["settings"])

    def test_admin_without_edit_gets_a_read_only_builder(self):
        self.login(admin_user("Rita"))
        page = self.client.get(change_url(self.form))
        self.assertEqual(page.status_code, 200)
        self.assertTrue(builder_config(page)["readOnly"])
        self.assertContains(page, "data-df-read-only")
        self.assertNotContains(page, 'name="_continue"')

    def test_draft_only_form_has_no_reserved_ids(self):
        draft = make_form(owner=self.owner, items=[question("q_one")])
        self.assertEqual(builder_config(self.client.get(change_url(draft)))["reservedIds"], [])


class ResponsesTabTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, version = make_published_form(owner=self.owner)
        first = respond(self.form, version, {"q_title": "One"})
        respond(self.form, version, {"q_title": "Two"}, reviewed=True)
        respond(self.form, version, {"q_title": "Draft"}, status=ResponseStatus.DRAFT, member=self.owner)
        self.first = first

    def test_counts_exclude_drafts_and_list_the_latest(self):
        page = self.client.get(change_url(self.form))
        self.assertEqual(page.context["responses_total"], 2)
        self.assertEqual((page.context["responses_reviewed"], page.context["responses_unreviewed"]), (1, 1))
        self.assertEqual([row["number"] for row in page.context["responses_latest"]], [2, 1])
        self.assertContains(page, f"?form__id__exact={self.form.pk}")
        self.assertContains(page, f"/admin/dynamic_forms/dynamicformexport/request/?form={self.form.pk}")
        self.assertContains(page, '<span class="df-tab-count">2</span>', html=False)

    def test_links_follow_the_capabilities(self):
        reader = grant(self.form, admin_user("Rhea"), "view_responses")
        self.login(reader)
        page = self.client.get(change_url(self.form))
        self.assertContains(page, "data-df-responses-list")
        self.assertNotContains(page, "data-df-responses-export")
        self.login(grant(self.form, admin_user("Esme"), "export_responses"))  # exporting also needs view_responses
        self.assertNotContains(self.client.get(change_url(self.form)), "data-df-responses-export")
        self.login(admin_user("Nora"))
        page = self.client.get(change_url(self.form))
        self.assertEqual(page.context["responses_total"], 2)
        self.assertNotContains(page, "data-df-responses-list")
        self.assertNotContains(page, "Grace Hopper")
