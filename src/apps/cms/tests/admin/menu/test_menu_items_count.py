"""The Menus changelist counts items without crashing on rows saved before the item shape was checked."""

from django.contrib.admin.sites import AdminSite
from django.core.cache import cache
from django.test import TestCase

from apps.cms.admin.layout.menu import MenuAdmin
from apps.cms.models import Menu


class MenuItemsCountTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = MenuAdmin(Menu, AdminSite())

    def test_counts_nested_object_items(self):
        menu = Menu(name="main", items=[{"label": "A", "children": [{"label": "A1"}, {"label": "A2"}]}, {"label": "B"}])
        self.assertEqual(self.admin.items_count(menu), 4)

    def test_ignores_malformed_items_instead_of_raising(self):
        menu = Menu(name="old", items=["text item", {"label": "A", "children": {"label": "not a list"}}, None])
        self.assertEqual(self.admin.items_count(menu), 1)

    def test_non_list_items_count_as_zero(self):
        self.assertEqual(self.admin.items_count(Menu(name="odd", items={"label": "object"})), 0)
