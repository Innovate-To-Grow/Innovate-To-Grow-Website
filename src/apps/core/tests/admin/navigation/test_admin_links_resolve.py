"""Every admin sidebar and tab link opens a real page, and every tab names an installed model.

A removed model (e.g. ``cms.StyleSheet``) left behind in ``UNFOLD["TABS"]`` keeps its tab on the
page while the link 404s; these tests fail on such leftovers instead.
"""

from django.apps import apps
from django.conf import settings
from django.test import SimpleTestCase
from django.urls import Resolver404, resolve


def _string_links(items):
    for item in items:
        link = item.get("link")
        if isinstance(link, str):
            yield item.get("title", link), link.split("?", 1)[0]


def _all_links():
    for tab in settings.UNFOLD["TABS"]:
        yield from _string_links(tab.get("items", []))
    for section in settings.UNFOLD["SIDEBAR"]["navigation"]:
        yield from _string_links(section.get("items", []))


class AdminLinksResolveTest(SimpleTestCase):
    def test_every_tab_model_is_installed(self):
        for tab in settings.UNFOLD["TABS"]:
            for label in tab.get("models", []):
                name = label["name"] if isinstance(label, dict) else label
                with self.subTest(model=name):
                    self.assertIsNotNone(apps.get_model(name))

    def test_every_admin_link_resolves_to_a_real_view(self):
        links = list(_all_links())
        self.assertTrue(links)
        for title, path in links:
            with self.subTest(title=title, path=path):
                try:
                    match = resolve(path)
                except Resolver404:
                    self.fail(f"{title}: {path} does not resolve")
                # The admin's catch-all answers every unknown /admin/ path with a 404.
                self.assertNotEqual(match.func.__name__, "catch_all_view", f"{title}: {path} is a 404")
