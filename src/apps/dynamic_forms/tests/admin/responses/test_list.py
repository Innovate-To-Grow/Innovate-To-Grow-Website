"""The responses list: only forms with view_responses, submitted by default, filters, search, answer columns and
no autocomplete leak."""

from datetime import timedelta

from django.utils import timezone

from apps.dynamic_forms.constants import ResponseStatus, SourceKind
from apps.dynamic_forms.tests.helpers import make_page, make_published_form

from ..support import AdminCase, admin_user, attach, file_items, grant, respond

LIST = "/admin/dynamic_forms/dynamicformresponse/"


class ResponseListTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = make_published_form(owner=self.owner, items=file_items(), title="Proposals")
        page = make_page(route="/apply", title="Apply")
        self.alpha = respond(
            self.form,
            self.version,
            {"q_title": "Solar canopy", "q_email": "ada@example.com"},
            extras={"q_email": {"verified": True, "verification": "form_code"}},
            label="Ada Lovelace",
            source_kind=SourceKind.PAGE,
            source_page=page,
            source_route="/apply",
            source_title="Apply",
        )
        self.beta = respond(
            self.form, self.version, {"q_title": "Water filter", "q_email": "bob@example.com"}, label="Bob"
        )
        self.gamma = respond(
            self.form,
            self.version,
            {"q_title": "Old page entry"},
            label="Cy",
            source_kind=SourceKind.PAGE,
            source_route="/old",
            source_title="Old page",
            reviewed=True,
        )
        attach(self.beta)
        self.draft = respond(
            self.form, self.version, {"q_title": "Unfinished"}, status=ResponseStatus.DRAFT, member=self.owner
        )
        other_form, other_version = make_published_form(owner=admin_user("Oz"))
        self.hidden = respond(other_form, other_version, {"q_title": "Elsewhere"})

    def listed(self, query=""):
        page = self.client.get(f"{LIST}{query}")
        self.assertEqual(page.status_code, 200)
        return {obj.pk for obj in page.context["cl"].result_list}

    def test_only_permitted_forms_and_submitted_by_default(self):
        self.assertEqual(self.listed(), {self.alpha.pk, self.beta.pk, self.gamma.pk})
        self.assertEqual(self.listed("?status=draft"), {self.draft.pk})

    def test_admin_without_view_responses_sees_nothing(self):
        self.login(grant(self.form, admin_user("Ed"), "edit", "export_responses"))
        self.assertEqual(self.listed(), set())
        self.assertEqual(self.client.get(f"{LIST}{self.alpha.pk}/change/").status_code, 302)

    def test_filters(self):
        self.assertEqual(self.listed(f"?form__id__exact={self.form.pk}"), {self.alpha.pk, self.beta.pk, self.gamma.pk})
        self.assertEqual(self.listed(f"?form__id__exact={self.hidden.form_id}"), set())
        self.assertEqual(self.listed("?source=/apply"), {self.alpha.pk})
        self.assertEqual(self.listed("?source=deleted_page"), {self.gamma.pk})
        self.assertEqual(self.listed("?source=standalone"), {self.beta.pk})
        self.assertEqual(self.listed("?verification=verified"), {self.alpha.pk})
        self.assertEqual(self.listed("?verification=unverified"), {self.beta.pk})
        self.assertEqual(self.listed("?verification=none"), {self.gamma.pk})
        self.assertEqual(self.listed("?attachments=yes"), {self.beta.pk})
        self.assertEqual(self.listed("?attachments=no"), {self.alpha.pk, self.gamma.pk})
        self.assertEqual(self.listed("?reviewed__exact=1"), {self.gamma.pk})

    def test_submitted_date_range_in_site_time(self):
        type(self.alpha).objects.filter(pk=self.alpha.pk).update(submitted_at=timezone.now() - timedelta(days=10))
        today = timezone.localdate().isoformat()
        self.assertEqual(
            self.listed(f"?submitted_at_from={today}&submitted_at_to={today}"), {self.beta.pk, self.gamma.pk}
        )
        earlier = (timezone.localdate() - timedelta(days=10)).isoformat()
        self.assertEqual(self.listed(f"?submitted_at_to={earlier}"), {self.alpha.pk})

    def test_search_by_number_respondent_and_answer_text(self):
        self.assertEqual(self.listed(f"?q=%23{self.beta.number}"), {self.beta.pk})
        self.assertEqual(self.listed("?q=lovelace"), {self.alpha.pk})
        self.assertEqual(self.listed("?q=water+filter"), {self.beta.pk})
        self.assertEqual(self.listed("?q=Elsewhere"), set())

    def test_columns_and_answer_columns_for_one_form(self):
        page = self.client.get(LIST)
        self.assertContains(page, "Standalone page")
        self.assertContains(page, "Old page (/old) — deleted page")
        self.assertContains(page, "1 verified")
        self.assertNotContains(page, "Solar canopy")
        page = self.client.get(f"{LIST}?form__id__exact={self.form.pk}")
        self.assertEqual(len(page.context["cl"].list_display), 9 + 4 + 1)
        self.assertContains(page, "Solar canopy")
        self.assertContains(page, "Project title")

    def test_autocomplete_gets_no_search(self):
        response = self.client.get(
            "/admin/autocomplete/",
            {"app_label": "dynamic_forms", "model_name": "dynamicformupload", "field_name": "response", "term": "Ada"},
        )
        self.assertIn(response.status_code, (403, 404))
        self.assertNotContains(response, "Ada", status_code=response.status_code)
