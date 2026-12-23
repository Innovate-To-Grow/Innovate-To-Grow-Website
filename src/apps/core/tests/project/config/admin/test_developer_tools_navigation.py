"""Developer Tools: the sidebar section for what the system keeps for itself (background jobs, encryption keys, the
JWT token tables), and the three tabs that give Check-in Records, Link Revocations and CSS History a place in the tab
row of the area they belong to."""

import uuid
from types import SimpleNamespace

from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

from apps.core.tests.admin.navigation.test_admin_index_navigation import _AdminIndexNavigationCase

ENTRIES = [
    ("Background Jobs", "/admin/core/backgroundjob/"),
    ("Encryption Keys", "/admin/authn/rsakeypair/"),
    ("Token Blacklist", "/admin/token_blacklist/outstandingtoken/"),
]
# The model, the tab's title and link, and the title of the tab it follows in its row.
ADDED_TABS = [
    ("event.checkinrecord", "Check-in Records", "/admin/event/checkinrecord/", "Check-ins"),
    ("mail.smslinkrevocation", "Link Revocations", "/admin/mail/smslinkrevocation/", "SMS Settings"),
    ("cms.customcssrevision", "CSS History", "/admin/cms/customcssrevision/", "Footer"),
]
_ID = uuid.UUID(int=1)


def _section(title):
    return next(section for section in settings.UNFOLD["SIDEBAR"]["navigation"] if section["title"] == title)


def _tab_group(model):
    return next(group for group in settings.UNFOLD["TABS"] if model in group.get("models", []))


class DeveloperToolsConfigTest(SimpleTestCase):
    def test_section_comes_last_and_lists_background_jobs_keys_and_tokens(self):
        navigation = settings.UNFOLD["SIDEBAR"]["navigation"]

        self.assertEqual(navigation[-1]["title"], "Developer Tools")
        self.assertEqual([(item["title"], item["link"]) for item in navigation[-1]["items"]], ENTRIES)

    def test_every_entry_is_for_every_admin_and_nobody_else(self):
        # No ``is_superuser``: it only mirrors ``is_staff`` (``apps.core.utils.access``), so it cannot narrow the audience.
        admin_user = SimpleNamespace(is_authenticated=True, is_active=True, is_staff=True)
        cases = [
            ("Admin", admin_user, True),
            ("inactive Admin", SimpleNamespace(is_authenticated=True, is_active=False, is_staff=True), False),
            ("regular member", SimpleNamespace(is_authenticated=True, is_active=True, is_staff=False), False),
            ("anonymous", AnonymousUser(), False),
        ]
        section = _section("Developer Tools")

        for entry in (section, *section["items"]):
            for label, user, visible in cases:
                request = RequestFactory().get("/admin/")
                request.user = user
                with self.subTest(entry=entry["title"], user=label):
                    self.assertIs(entry["permission"](request), visible)

    def test_the_two_single_page_entries_have_no_tab_row(self):
        tab_links = {item["link"] for group in settings.UNFOLD["TABS"] for item in group["items"]}

        self.assertNotIn("/admin/core/backgroundjob/", tab_links)
        self.assertNotIn("/admin/authn/rsakeypair/", tab_links)

    def test_token_blacklist_is_one_entry_over_two_tabs(self):
        group = _tab_group("token_blacklist.outstandingtoken")

        self.assertEqual(group["models"], ["token_blacklist.outstandingtoken", "token_blacklist.blacklistedtoken"])
        self.assertEqual(
            group["items"],
            [
                {"title": "Outstanding Tokens", "link": "/admin/token_blacklist/outstandingtoken/"},
                {"title": "Blacklisted Tokens", "link": "/admin/token_blacklist/blacklistedtoken/"},
            ],
        )
        # The sidebar link is the first tab's, which is how Unfold ties the entry to the whole row.
        self.assertEqual(dict(ENTRIES)["Token Blacklist"], group["items"][0]["link"])

    def test_added_tabs_follow_their_neighbour_and_their_model_shows_the_row(self):
        for model, title, link, after in ADDED_TABS:
            group = _tab_group(model)
            titles = [item["title"] for item in group["items"]]
            with self.subTest(tab=title):
                self.assertEqual(group["items"][titles.index(after) + 1], {"title": title, "link": link})
        # Unfold moves the last tabs of a full row behind "···": the audit trail goes there, not SMS Settings.
        self.assertEqual(_tab_group("cms.customcssrevision")["items"][-1]["title"], "CSS History")
        self.assertEqual(_tab_group("mail.smslinkrevocation")["items"][-1]["title"], "Link Revocations")


class DeveloperToolsActivationTest(SimpleTestCase):
    """Unfold lights an entry on every page of it (list, add, change), and on every tab of its group."""

    def _lit(self, path):
        request = RequestFactory().get(path)
        request.user = SimpleNamespace(is_authenticated=True, is_active=True, is_staff=True)
        return [
            item["title"]
            for section in admin.site.get_sidebar_list(request)
            for item in section["items"]
            if item["active"]
        ]

    def test_each_page_keeps_exactly_its_own_entry_lit(self):
        pages = {
            "Background Jobs": ["/admin/core/backgroundjob/", f"/admin/core/backgroundjob/{_ID}/change/"],
            "Encryption Keys": [
                "/admin/authn/rsakeypair/",
                "/admin/authn/rsakeypair/add/",
                f"/admin/authn/rsakeypair/{_ID}/change/",
            ],
            "Token Blacklist": [
                "/admin/token_blacklist/outstandingtoken/",
                "/admin/token_blacklist/outstandingtoken/1/change/",
                "/admin/token_blacklist/blacklistedtoken/",
                "/admin/token_blacklist/blacklistedtoken/add/",
                "/admin/token_blacklist/blacklistedtoken/1/change/",
            ],
            "Page Content": ["/admin/cms/customcssrevision/", f"/admin/cms/customcssrevision/{_ID}/change/"],
            "Events & Registrations": ["/admin/event/checkinrecord/", f"/admin/event/checkinrecord/{_ID}/change/"],
            "Broadcast Campaigns": ["/admin/mail/smslinkrevocation/", f"/admin/mail/smslinkrevocation/{_ID}/change/"],
        }

        for entry, paths in pages.items():
            for path in paths:
                with self.subTest(path=path):
                    self.assertEqual(self._lit(path), [entry])

    def test_neighbouring_tabs_still_light_the_same_entries(self):
        for path, entry in (
            ("/admin/cms/footercontent/", "Page Content"),
            ("/admin/event/checkin/", "Events & Registrations"),
            ("/admin/mail/smslinktoken/", "Broadcast Campaigns"),
        ):
            with self.subTest(path=path):
                self.assertEqual(self._lit(path), [entry])


class DeveloperToolsRenderTest(_AdminIndexNavigationCase):
    def test_dashboard_lists_the_section_after_site_settings(self):
        response = self.client.get(reverse("admin:index"))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertLess(html.index("Site Settings"), html.index("Developer Tools"))
        for title, link in ENTRIES:
            self.assertContains(response, f'href="{link}"')
            self.assertContains(response, title)
        section = next(s for s in response.context["sidebar_navigation"] if s["title"] == "Developer Tools")
        self.assertTrue(all(item["has_permission"] for item in section["items"]))

    def test_each_page_renders_with_its_tab_row_and_one_lit_entry(self):
        pages = [  # URL name, the sidebar entry that stays lit, and the active tab (None: the page has no tab row)
            ("admin:core_backgroundjob_changelist", "Background Jobs", None),
            ("admin:authn_rsakeypair_changelist", "Encryption Keys", None),
            ("admin:token_blacklist_outstandingtoken_changelist", "Token Blacklist", "Outstanding Tokens"),
            ("admin:token_blacklist_blacklistedtoken_changelist", "Token Blacklist", "Blacklisted Tokens"),
            ("admin:cms_customcssrevision_changelist", "Page Content", "CSS History"),
            ("admin:event_checkinrecord_changelist", "Events & Registrations", "Check-in Records"),
            ("admin:mail_smslinkrevocation_changelist", "Broadcast Campaigns", "Link Revocations"),
        ]

        for name, entry, tab in pages:
            url = reverse(name)
            with self.subTest(page=name):
                response = self.client.get(url)
                lit = [i["title"] for s in response.context["sidebar_navigation"] for i in s["items"] if i["active"]]

                self.assertEqual(response.status_code, 200)
                self.assertEqual(lit, [entry])
                if tab is None:
                    self.assertNotContains(response, 'id="tabs-items"')
                    continue
                html = response.content.decode()
                row = html[html.index('id="tabs-items"') : html.index("</nav>", html.index('id="tabs-items"'))]
                self.assertEqual(row.count('class="active"'), 1)
                self.assertIn(f'href="{url}" class="active"', row)
                self.assertIn(tab, row)
