"""GET /layout/ keeps serving the site navigation when stored layout data is malformed or stale."""

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.cms.models import FooterContent, Menu
from apps.cms.models.content.layout.footer_content import FOOTER_CACHE_KEY


def _item(title, url, **extra):
    return {"type": "app", "title": title, "url": url, "icon": "", "open_in_new_tab": False, "children": [], **extra}


class MalformedMenuItemsTests(TestCase):
    """Menu.items is free JSON written by the raw admin editor, System Intelligence or imports (no model clean on create)."""

    def setUp(self):
        cache.clear()
        self.client = APIClient(raise_request_exception=False)

    def _served_items(self, items):
        Menu.objects.all().delete()
        Menu.objects.create(name="main", display_name="Main", items=items)
        cache.clear()
        response = self.client.get("/layout/")
        self.assertEqual(response.status_code, 200)
        return response.json()["menus"][0]["items"]

    def test_non_object_items_are_dropped(self):
        items = self._served_items(["Home", 7, None, {"title": "About", "url": "/about"}])
        self.assertEqual(items, [_item("About", "/about")])

    def test_items_that_are_not_a_list_serve_an_empty_menu(self):
        self.assertEqual(self._served_items({"title": "Home", "url": "/"}), [])
        self.assertEqual(self._served_items("Home"), [])

    def test_children_that_are_not_a_list_are_treated_as_none(self):
        for children in ({"title": "Team", "url": "/team"}, "none", 3):
            with self.subTest(children=children):
                items = self._served_items([{"title": "About", "url": "/about", "children": children}])
                self.assertEqual(items, [_item("About", "/about")])

    def test_malformed_children_entries_are_dropped(self):
        items = self._served_items([{"title": "About", "url": "/about", "children": ["x", {"title": "Team"}]}])
        self.assertEqual(items, [_item("About", "/about", children=[_item("Team", "#")])])

    def test_text_fields_are_always_strings(self):
        items = self._served_items([{"type": None, "title": {"en": "About"}, "url": 2026, "icon": ["x"]}])
        self.assertEqual(items, [_item("", "2026")])

    def test_well_formed_menu_is_unchanged(self):
        stored = [
            {"type": "home", "title": "Home", "url": "/ignored", "icon": "fa-home", "open_in_new_tab": False},
            _item("Events", "/events", children=[_item("Schedule", "/schedule", type="external")]),
        ]
        items = self._served_items(stored)
        self.assertEqual(items[0], _item("Home", "/", type="home", icon="fa-home"))
        self.assertEqual(items[1], stored[1])


class FooterCacheInvalidationTests(TestCase):
    """The active footer has its own cache entry under /layout/; writers that skip save()/delete() must clear it."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def _served_footer(self):
        footer = self.client.get("/layout/").json()["footer"]
        return footer and footer["content"]

    def test_bulk_delete_of_the_active_footer_stops_serving_it(self):
        FooterContent.objects.create(name="Old", slug="old", is_active=True, content={"copyright": "Old footer"})
        self.assertEqual(self._served_footer(), {"copyright": "Old footer"})

        with self.captureOnCommitCallbacks(execute=True):
            FooterContent.objects.filter(slug="old").delete()  # what the admin "Delete selected" action runs

        self.assertIsNone(self._served_footer())

    def test_commit_clears_a_footer_re_cached_while_the_save_was_open(self):
        footer = FooterContent.objects.create(name="Main", slug="main", is_active=True, content={"copyright": "A"})
        self.assertEqual(self._served_footer(), {"copyright": "A"})

        with self.captureOnCommitCallbacks(execute=True):
            footer.content = {"copyright": "B"}
            footer.save()
            # A request racing the open transaction re-caches the old footer row.
            cache.set(FOOTER_CACHE_KEY, FooterContent(name="Main", content={"copyright": "A"}), 300)

        self.assertEqual(self._served_footer(), {"copyright": "B"})
