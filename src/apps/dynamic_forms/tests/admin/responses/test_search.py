"""Response search matches what respondents answered (the answers' display text), never the snapshot's JSON keys,
question metadata or ids, and finds non-ASCII answers on every database."""

from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.services.answers import search_text
from apps.dynamic_forms.tests.helpers import make_published_form

from ..support import AdminCase, file_items, respond

LIST = "/admin/dynamic_forms/dynamicformresponse/"


class ResponseSearchTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = make_published_form(owner=self.owner, items=file_items(), title="Proposals")
        self.plain = respond(
            self.form,
            self.version,
            {"q_title": "Solar canopy", "q_email": "ada@example.com"},
            extras={"q_email": {"verified": True, "verification": "form_code"}},
            label="Ada",
        )
        self.accented = respond(self.form, self.version, {"q_title": "Proyecto de José Núñez"}, label="Guest")

    def listed(self, term):
        page = self.client.get(LIST, {"q": term})
        self.assertEqual(page.status_code, 200)
        return {obj.pk for obj in page.context["cl"].result_list}

    def test_json_keys_and_metadata_never_match(self):
        for term in ("verified", "label", "type", "form_code", "q_title", "Project title"):
            with self.subTest(term=term):
                self.assertEqual(self.listed(term), set())

    def test_answer_text_matches_including_non_ascii(self):
        self.assertEqual(self.listed("canopy"), {self.plain.pk})
        self.assertEqual(self.listed("ada@example"), {self.plain.pk})
        self.assertEqual(self.listed("José"), {self.accented.pk})
        self.assertEqual(self.listed("Núñez"), {self.accented.pk})

    def test_search_text_follows_the_answers_and_drafts_have_none(self):
        stored = DynamicFormResponse.objects.get(pk=self.plain.pk)
        self.assertEqual(stored.search_text, search_text(stored.answers))
        self.assertIn("Solar canopy", stored.search_text)
        self.assertNotIn("verified", stored.search_text)
        draft = respond(self.form, self.version, {"q_title": "Unfinished"}, status="draft", member=self.owner)
        self.assertEqual(DynamicFormResponse.objects.get(pk=draft.pk).search_text, "")
