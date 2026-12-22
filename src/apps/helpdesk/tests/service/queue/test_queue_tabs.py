"""Helpdesk → the Queue and Settings tab groups. The sidebar shows one entry per group (Queue, Settings); the tabs
hold the views of the ticket list and the configuration pages. A ticket page lights the view of the list it was
opened from, which Django carries in the page's ``_changelist_filters`` (the list's query, URL-encoded). "Everything"
(mail=all) is the Queue, not "Automated & Spam". Tickets have no owner (I2G-HELPDESK-01): there are no assignee or
group tabs, and a page still carrying an old assignee or group view lights the Queue."""

import uuid
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.urls import reverse

from config.settings.base.integrations.admin.layout import navigation

from ...helpers import helpdesk_staff
from ...helpers.service import new_ticket

VIEWS = {
    "": ["Queue"],
    "mail=all": ["Queue"],
    "mail=all&status=any": ["Queue"],
    "status=done": ["Queue"],
    "assignee=me": ["Queue"],
    "group=mine": ["Queue"],
    "reply=awaiting": ["Awaiting Reply"],
    "sla=breached": ["SLA Breached"],
    "mail=automated&status=any": ["Automated & Spam"],
}
QUEUE_TABS = [
    ("Queue", "/admin/helpdesk/ticket/"),
    ("Awaiting Reply", "/admin/helpdesk/ticket/?reply=awaiting"),
    ("SLA Breached", "/admin/helpdesk/ticket/?sla=breached"),
    ("Automated & Spam", "/admin/helpdesk/ticket/?mail=automated&status=any"),
    ("Ingest Problems", "/admin/helpdesk/ingestrecord/"),
]
SETTINGS_TABS = [
    ("Categories", "/admin/helpdesk/ticketcategory/"),
    ("SLA Targets", "/admin/helpdesk/slatarget/"),
    ("Response Templates", "/admin/helpdesk/responsetemplate/"),
    ("Settings", "/admin/helpdesk/helpdesksettings/"),
]


def tab_group(model):
    return next(tab for tab in settings.UNFOLD["TABS"] if model in tab.get("models", []))


class TabGroupTests(TestCase):
    def test_the_sidebar_shows_one_entry_per_tab_group(self):
        section = next(item for item in navigation.SIDEBAR["navigation"] if item["title"] == "Helpdesk")
        self.assertEqual(
            [(item["title"], item["link"]) for item in section["items"]],
            [("Queue", "/admin/helpdesk/ticket/"), ("Settings", "/admin/helpdesk/helpdesksettings/")],
        )

    def test_the_queue_tabs_are_the_views_of_the_list_and_ingest_problems(self):
        group = tab_group("helpdesk.ticket")
        self.assertEqual(
            group["models"],
            ["helpdesk.ticket", {"name": "helpdesk.ticket", "detail": True}, "helpdesk.ingestrecord"],
        )
        self.assertEqual([(item["title"], item["link"]) for item in group["items"]], QUEUE_TABS)

    def test_the_settings_tabs_are_the_configuration_pages(self):
        group = tab_group("helpdesk.ticketcategory")
        self.assertEqual(
            group["models"],
            [
                "helpdesk.ticketcategory",
                "helpdesk.slatarget",
                "helpdesk.responsetemplate",
                {"name": "helpdesk.helpdesksettings", "detail": True},
            ],
        )
        self.assertEqual([(item["title"], item["link"]) for item in group["items"]], SETTINGS_TABS)


class TicketPageTabTests(TestCase):
    def setUp(self):
        cache.clear()

    def active(self, path) -> list[str]:
        request = RequestFactory().get(path)
        items = tab_group("helpdesk.ticket")["items"]
        return [item["title"] for item in items if callable(item.get("active")) and item["active"](request)]

    def test_a_ticket_page_lights_the_view_it_was_opened_from(self):
        page = f"/admin/helpdesk/ticket/{uuid.uuid4()}/change/"
        for filters, expected in VIEWS.items():
            with self.subTest(filters):
                self.assertEqual(self.active(f"{page}?{urlencode({'_changelist_filters': filters})}"), expected)
        self.assertEqual(self.active(page), ["Queue"])

    def test_the_list_itself_lights_the_same_tabs(self):
        for query, expected in VIEWS.items():
            with self.subTest(query):
                self.assertEqual(self.active(f"/admin/helpdesk/ticket/?{query}"), expected)
        self.assertEqual(self.active("/admin/helpdesk/ingestrecord/"), [])

    def test_the_lists_links_carry_the_view_to_the_ticket_page(self):
        self.client.force_login(helpdesk_staff())
        ticket = new_ticket()

        response = self.client.get(f"{reverse('admin:helpdesk_ticket_changelist')}?sla=none")

        carried = urlencode({"_changelist_filters": "sla=none"})
        link = f"{reverse('admin:helpdesk_ticket_change', args=[ticket.pk])}?{carried}"
        self.assertContains(response, f'href="{link}"')
        self.assertEqual(self.active(link), ["Queue"])


class RenderedTabTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client.force_login(helpdesk_staff())

    def test_ticket_and_ingest_pages_render_the_queue_tabs(self):
        for url in (reverse("admin:helpdesk_ticket_changelist"), reverse("admin:helpdesk_ingestrecord_changelist")):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="tabs-items"')
                for _title, link in QUEUE_TABS:
                    self.assertContains(response, f'href="{link.replace("&", "&amp;")}"')

    def test_configuration_pages_render_the_settings_tabs(self):
        for name in ("ticketcategory", "slatarget", "responsetemplate", "helpdesksettings"):
            with self.subTest(name):
                response = self.client.get(reverse(f"admin:helpdesk_{name}_changelist"), follow=True)

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="tabs-items"')
                for _title, link in SETTINGS_TABS:
                    self.assertContains(response, f'href="{link}"')

    def test_each_view_of_the_ticket_list_lights_its_own_tab(self):
        for query, (_title, link) in (
            ("", QUEUE_TABS[0]),
            ("?mail=all&status=any", QUEUE_TABS[0]),
            ("?reply=awaiting", QUEUE_TABS[1]),
            ("?sla=breached", QUEUE_TABS[2]),
            ("?mail=automated&status=any", QUEUE_TABS[3]),
        ):
            with self.subTest(query=query):
                response = self.client.get(f"{reverse('admin:helpdesk_ticket_changelist')}{query}")

                self.assertContains(response, f'href="{link.replace("&", "&amp;")}" class="active"')
                self.assertContains(response, 'class="active"', count=1)

    def test_a_ticket_page_renders_the_queue_tabs_and_lights_the_view_it_was_opened_from(self):
        ticket = new_ticket()
        page = reverse("admin:helpdesk_ticket_change", args=[ticket.pk])
        for filters, (_title, link) in (
            ("", QUEUE_TABS[0]),
            ("reply=awaiting", QUEUE_TABS[1]),
            ("assignee=me", QUEUE_TABS[0]),
        ):
            with self.subTest(filters):
                response = self.client.get(f"{page}?{urlencode({'_changelist_filters': filters})}")

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="tabs-items"')
                self.assertContains(response, f'href="{link.replace("&", "&amp;")}" class="active"')
                self.assertContains(response, 'class="active"', count=1)
