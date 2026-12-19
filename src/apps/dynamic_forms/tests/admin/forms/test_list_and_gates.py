"""The forms list (columns, filters, search, import tool, no generic export) and who may open which form page."""

from django.urls import reverse

from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.tests.helpers import make_form, make_member, make_published_form, place_form

from ..support import AdminCase, admin_user, form_url, grant, respond

CHANGELIST = "/admin/dynamic_forms/dynamicform/"


class FormListTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.live, version = make_published_form(owner=self.owner, title="Sponsor intake", slug="sponsor-intake")
        respond(self.live, version, {"q_title": "A"})
        respond(self.live, version, {"q_title": "B"}, status=ResponseStatus.DRAFT, member=self.owner)
        place_form(self.live)
        self.draft = make_form(owner=self.owner, title="Judging rubric", slug="judging-rubric")

    def test_columns(self):
        page = self.client.get(CHANGELIST)
        self.assertEqual(page.status_code, 200)
        rows = {obj.pk: obj for obj in page.context["cl"].result_list}
        self.assertEqual(rows[self.live.pk].submitted_count, 1)
        self.assertEqual(rows[self.draft.pk].submitted_count, 0)
        self.assertContains(page, "Open")
        self.assertContains(page, "Draft")
        self.assertContains(page, "/apply")
        self.assertContains(page, form_url("import"))

    def test_filters_and_search(self):
        page = self.client.get(f"{CHANGELIST}?lifecycle_state__exact=draft")
        self.assertEqual([obj.pk for obj in page.context["cl"].result_list], [self.draft.pk])
        page = self.client.get(f"{CHANGELIST}?q=sponsor-intake")
        self.assertEqual([obj.pk for obj in page.context["cl"].result_list], [self.live.pk])
        page = self.client.get(f"{CHANGELIST}?q=rubric")
        self.assertEqual([obj.pk for obj in page.context["cl"].result_list], [self.draft.pk])

    def test_no_generic_export_or_bulk_delete(self):
        for model in ("dynamicform", "dynamicformresponse", "dynamicformauditevent"):
            page = self.client.get(f"/admin/dynamic_forms/{model}/")
            with self.subTest(model=model):
                self.assertNotContains(page, 'value="export_data"')
                self.assertNotContains(page, 'value="delete_selected"')
        posted = {"action": "export_data", "_selected_action": [str(self.live.pk)], "index": "0"}
        response = self.client.post(CHANGELIST, posted)
        self.assertNotIn("Content-Disposition", response)


class FormPageGateTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, _version = make_published_form(owner=self.owner)
        self.other = admin_user("Ivy")

    def test_every_admin_may_list_open_and_copy(self):
        self.login(self.other)
        for url in (
            CHANGELIST,
            reverse("admin:dynamic_forms_dynamicform_add"),
            reverse("admin:dynamic_forms_dynamicform_change", args=[self.form.pk]),
            form_url("duplicate", self.form),
            form_url("export_design", self.form),
            form_url("import"),
            form_url("picker_options"),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_grant_holders_only(self):
        self.login(self.other)
        gated = {
            "publish": "publish",
            "close": "publish",
            "archive": "publish",
            "access": "manage_access",
        }
        for name in gated:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(form_url(name, self.form)).status_code, 403)
                self.assertEqual(self.client.post(form_url(name, self.form)).status_code, 403)
        delete = reverse("admin:dynamic_forms_dynamicform_delete", args=[self.form.pk])
        self.assertEqual(self.client.get(delete).status_code, 403)
        grant(self.form, self.other, "publish")
        self.assertEqual(self.client.get(form_url("close", self.form)).status_code, 200)
        self.assertEqual(self.client.get(form_url("access", self.form)).status_code, 403)

    def test_object_tools_follow_the_capabilities(self):
        self.login(grant(self.form, self.other, "edit"))
        page = self.client.get(reverse("admin:dynamic_forms_dynamicform_change", args=[self.form.pk]))
        tools = [tool["name"] for tool in page.context["df_tools"]]
        self.assertEqual(tools, ["duplicate", "export_design"])
        self.login(self.owner)
        page = self.client.get(reverse("admin:dynamic_forms_dynamicform_change", args=[self.form.pk]))
        tools = [tool["name"] for tool in page.context["df_tools"]]
        self.assertEqual(tools, ["publish", "close", "archive", "duplicate", "export_design", "access"])

    def test_members_never_reach_the_pages(self):
        self.login(make_member(email="member@example.com"))
        for url in (CHANGELIST, form_url("picker_options"), form_url("preview_definition") + f"?slug={self.form.slug}"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn("/admin/login/", response["Location"])

    def test_unknown_form_is_404(self):
        self.assertEqual(
            self.client.get(
                "/admin/dynamic_forms/dynamicform/00000000-0000-0000-0000-000000000000/publish/"
            ).status_code,
            404,
        )
