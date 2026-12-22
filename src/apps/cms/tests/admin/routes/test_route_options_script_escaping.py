"""The Menu and Footer editors inline the route options in a <script>: page titles must not end that script."""

import json

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.cms.admin.layout.route_options import build_route_editor_context
from apps.cms.models import CMSPage
from apps.event.tests.helpers import make_admin

TITLE = "Probe</script><script>window.__pwned=1</script>"


class RouteOptionsScriptEscapingTests(TestCase):
    def setUp(self):
        cache.clear()
        CMSPage.objects.create(slug="escape-probe", route="/escape-probe", title=TITLE, status="published")
        self.client.force_login(make_admin(email="route-options-admin@example.com"))

    def test_context_escapes_script_breaking_characters_and_stays_valid_json(self):
        context = build_route_editor_context()

        self.assertNotIn("</script>", context["cms_routes_json"])
        self.assertIn("\\u003C/script\\u003E", context["cms_routes_json"])
        cms_routes = json.loads(context["cms_routes_json"])
        self.assertIn({"url": "/escape-probe", "title": TITLE}, cms_routes)
        self.assertEqual(json.loads(context["app_routes_json"])[0]["url"], "/news")

    def test_menu_and_footer_editors_do_not_inline_the_raw_title(self):
        for name in ("admin:cms_menu_add", "admin:cms_footercontent_add"):
            with self.subTest(view=name):
                response = self.client.get(reverse(name))
                html = response.content.decode()

                self.assertEqual(response.status_code, 200)
                self.assertNotIn("</script><script>window.__pwned=1", html)
                self.assertIn("Probe\\u003C/script\\u003E\\u003Cscript\\u003Ewindow.__pwned=1", html)
