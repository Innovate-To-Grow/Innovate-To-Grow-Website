"""Every model registered in the admin can be opened from the sidebar, directly or through a tab row.

A model nobody links is reachable only by typing its URL or searching its name. When this fails after you registered a
model admin: give the page a sidebar entry (``layout/navigation.py``), or a tab in the row of the page it belongs with
(``tabs/``, or the area's module in ``sections/``), and list the model in that group's ``models`` so the row also shows
on the new page. A page that must stay unlisted goes in ``UNLISTED_ON_PURPOSE`` with the reason.
"""

from django.conf import settings
from django.contrib import admin
from django.test import SimpleTestCase
from django.urls import reverse

# "app_label.model": why that page must not be linked. Empty: every admin page has a home today.
UNLISTED_ON_PURPOSE: dict[str, str] = {}


def _list_paths():
    """The changelist path of every registered model, by ``app_label.model``."""
    return {
        model._meta.label_lower: reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist")
        for model in admin.site._registry
    }


def _paths(items):
    return {item["link"].split("?", 1)[0] for item in items if isinstance(item["link"], str)}


def _model_name(entry):
    return entry if isinstance(entry, str) else entry["name"]


class AdminModelReachabilityTest(SimpleTestCase):
    def setUp(self):
        self.pages = _list_paths()
        self.tabs = settings.UNFOLD["TABS"]
        self.sidebar = _paths(item for section in settings.UNFOLD["SIDEBAR"]["navigation"] for item in section["items"])

    def test_every_registered_model_is_linked_from_the_sidebar_or_a_tab_row(self):
        reachable = set(self.sidebar)
        for group in self.tabs:
            if _paths(group["items"]) & self.sidebar:  # a sidebar entry opens a page that shows this row
                reachable |= _paths(group["items"])

        unreachable = sorted(
            label for label, path in self.pages.items() if path not in reachable and label not in UNLISTED_ON_PURPOSE
        )

        self.assertEqual(unreachable, [], "Registered in the admin but not linked from the sidebar or a tab row.")

    def test_every_model_of_a_tab_group_has_a_tab_in_it(self):
        # The row shows on that model's list page, so a model without its own tab leaves a row that cannot reach it.
        missing = sorted(
            f"{_model_name(entry)} (group of {group['items'][0]['title']})"
            for group in self.tabs
            for entry in group.get("models", [])
            if self.pages[_model_name(entry)] not in _paths(group["items"])
        )

        self.assertEqual(missing, [], "Listed in a tab group's models, but the group has no tab for it.")

    def test_every_tab_of_a_model_page_lists_that_model_in_its_group(self):
        # Without it the row disappears on the very page the tab opens.
        by_path = {path: label for label, path in self.pages.items()}
        missing = sorted(
            f"{by_path[path]} (tab of {group['items'][0]['title']})"
            for group in self.tabs
            if "models" in group
            for path in _paths(group["items"])
            if path in by_path and by_path[path] not in {_model_name(entry) for entry in group["models"]}
        )

        self.assertEqual(missing, [], "Has a tab, but is not listed in its group's models.")

    def test_unlisted_pages_are_registered_and_really_unlinked(self):
        # An entry must not outlive its reason: a model that got a link (or was removed) has to leave the list.
        self.assertEqual(sorted(set(UNLISTED_ON_PURPOSE) - set(self.pages)), [], "Not registered any more.")
        linked = set(self.sidebar) | {path for group in self.tabs for path in _paths(group["items"])}
        stale = sorted(label for label in UNLISTED_ON_PURPOSE if self.pages.get(label) in linked)

        self.assertEqual(stale, [], "Listed as unlisted on purpose, but linked now.")
