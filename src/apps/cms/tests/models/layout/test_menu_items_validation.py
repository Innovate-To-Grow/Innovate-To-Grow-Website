"""Menu.clean() refuses item shapes the public /layout/ endpoint cannot serve."""

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.cms.models import Menu
from apps.cms.models.content.layout.menu import default_menu_items


def _menu(items):
    return Menu(name="main", display_name="Main", items=items)


class MenuItemsValidationTests(TestCase):
    def assert_items_error(self, items, fragment):
        with self.assertRaises(ValidationError) as caught:
            _menu(items).full_clean()
        messages = caught.exception.message_dict["items"]
        self.assertTrue(any(fragment in message for message in messages), messages)

    def test_items_must_be_a_list(self):
        self.assert_items_error({"title": "Home", "url": "/"}, "Menu items must be a JSON array")

    def test_every_item_must_be_an_object(self):
        self.assert_items_error([{"title": "Home", "url": "/"}, "About"], "Item 2 must be an object")

    def test_children_must_be_a_list(self):
        for children in ({"title": "Team", "url": "/team"}, "none"):
            with self.subTest(children=children):
                self.assert_items_error(
                    [{"title": "About", "url": "/about", "children": children}], "Item 1: 'children'"
                )

    def test_nested_children_are_checked(self):
        items = [{"title": "About", "url": "/about", "children": [{"title": "Team", "url": "/team", "children": [5]}]}]
        self.assert_items_error(items, "Item 1 > item 1 > item 1 must be an object")

    def test_text_and_flag_types(self):
        self.assert_items_error([{"title": ["About"], "url": "/about"}], "Item 1: 'title' must be text")
        self.assert_items_error([{"title": "About", "url": None}], "Item 1: 'url' must be text")
        self.assert_items_error([{"title": "About", "url": "/a", "open_in_new_tab": "yes"}], "'open_in_new_tab'")

    def test_items_written_by_the_menu_editor_are_valid(self):
        items = [
            *default_menu_items(),
            {
                "type": "external",
                "title": "Partners",
                "url": "https://example.org/partners",
                "icon": "",
                "open_in_new_tab": True,
                "children": [{"type": "app", "title": "Team", "url": "/team", "icon": "", "open_in_new_tab": False}],
            },
            {"type": "app", "title": "News", "url": "/news", "children": None},
        ]
        _menu(items).full_clean()
