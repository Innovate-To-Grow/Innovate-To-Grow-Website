"""/forms/<slug> belongs to the SPA's standalone Dynamic Form page: no CMS page or redirect can claim it."""

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.cms.app_routes import PUBLIC_APP_ROUTE_PATTERNS
from apps.cms.models import CMSPage, RouteRedirect
from apps.cms.services.routing import match_public_app_route, page_route_conflicts, redirect_mapping_conflicts


class FormsRouteReservedTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_pattern_is_registered(self):
        self.assertIn("/forms/:formSlug", PUBLIC_APP_ROUTE_PATTERNS)
        self.assertEqual(match_public_app_route("/forms/project-proposal"), "/forms/:formSlug")
        self.assertEqual(match_public_app_route("/Forms/Project-Proposal"), "/forms/:formSlug")

    def test_only_a_single_slug_segment_is_reserved(self):
        self.assertIsNone(match_public_app_route("/forms"))
        self.assertIsNone(match_public_app_route("/forms/a/b"))
        self.assertIsNone(match_public_app_route("/platforms/apply"))

    def test_a_cms_page_cannot_take_a_form_route(self):
        _route, conflicts = page_route_conflicts("/forms/apply")
        self.assertIn("application_route", {conflict.code for conflict in conflicts})

        page = CMSPage(slug="apply-form", route="/forms/apply", title="Apply", status="draft")
        with self.assertRaises(ValidationError):
            page.full_clean()

    def test_a_cms_page_may_still_live_at_forms(self):
        _route, conflicts = page_route_conflicts("/forms")
        self.assertEqual([conflict.code for conflict in conflicts], [])

    def test_a_redirect_cannot_hijack_a_form_route(self):
        CMSPage.objects.create(slug="apply", route="/apply", title="Apply", status="published")

        _source, _destination, conflicts = redirect_mapping_conflicts("/forms/apply", "/apply")

        self.assertIn("application_route", {conflict.code for conflict in conflicts})
        self.assertFalse(RouteRedirect.objects.exists())
