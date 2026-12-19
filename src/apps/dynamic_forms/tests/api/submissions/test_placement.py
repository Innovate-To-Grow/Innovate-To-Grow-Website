"""The submission's source is verified server-side against a PUBLISHED placement of the form."""

from apps.cms.models import SiteSettings
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase
from apps.dynamic_forms.tests.helpers import make_form, make_page, place_form

ANSWERS = {"q_title": "Solar bikes"}


class PlacementTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish()
        self.page = make_page(route="/apply", title="Apply now")
        self.block = place_form(self.form, self.page, sort_order=2)

    def test_two_pages_share_one_response_list_with_accurate_sources(self):
        other_page = make_page(route="/partners", title="Partners")
        other_block = place_form(self.form, other_page, sort_order=0)
        first = self.submit(
            self.form, self.version, ANSWERS, source={"kind": "page", "route": "/apply", "sort_order": 2}
        )
        second = self.submit(
            self.form, self.version, ANSWERS, source={"kind": "page", "route": "/partners/?ref=x#top", "sort_order": 0}
        )
        self.assertEqual((first.status_code, second.status_code), (201, 201))
        rows = {row.number: row for row in DynamicFormResponse.objects.filter(form=self.form)}
        self.assertEqual(
            (rows[1].source_kind, rows[1].source_page, rows[1].source_block_id, rows[1].source_sort_order),
            ("page", self.page, self.block.pk, 2),
        )
        self.assertEqual((rows[1].source_route, rows[1].source_title), ("/apply", "Apply now"))
        self.assertEqual((rows[2].source_page, rows[2].source_block_id), (other_page, other_block.pk))
        self.assertEqual(rows[2].source_route, "/partners")

    def test_the_homepage_placement_resolves_at_the_root(self):
        home = make_page(route="/home", title="Home")
        block = place_form(self.form, home, sort_order=1)
        SiteSettings.objects.update_or_create(pk=1, defaults={"homepage_page": home})
        response = self.submit(self.form, self.version, ANSWERS, source={"kind": "page", "route": "/", "sort_order": 1})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(DynamicFormResponse.objects.get().source_block_id, block.pk)

    def test_forged_placements_are_refused(self):
        draft_page = make_page(route="/draft-page", status="draft")
        place_form(self.form, draft_page, sort_order=0)
        other_form = make_form()
        place_form(other_form, make_page(route="/elsewhere"), sort_order=0)
        sources = (
            {"kind": "page", "route": "/apply", "sort_order": 3},
            {"kind": "page", "route": "/apply", "sort_order": "2"},
            {"kind": "page", "route": "/nope", "sort_order": 2},
            {"kind": "page", "route": "/draft-page", "sort_order": 0},
            {"kind": "page", "route": "/elsewhere", "sort_order": 0},
            {"kind": "page"},
            {"kind": "embed"},
            {},
        )
        for source in sources:
            with self.subTest(source=source):
                response = self.submit(self.form, self.version, ANSWERS, source=source)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], "invalid_request")
        self.assertFalse(DynamicFormResponse.objects.exists())

    def test_standalone_needs_the_standalone_page(self):
        self.form.allow_standalone_page = False
        self.form.save()
        response = self.submit(self.form, self.version, ANSWERS, source={"kind": "standalone"})
        self.assertEqual((response.status_code, response.data["code"]), (400, "invalid_request"))
