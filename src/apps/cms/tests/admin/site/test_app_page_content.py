from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.cms.models import AppPageContent
from apps.event.tests.helpers import make_admin


class AppPageContentAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(make_admin(email="page-editor@example.org"))
        self.page, _ = AppPageContent.objects.update_or_create(route="/news", defaults={"title": "News"})
        self.url = reverse("admin:cms_apppagecontent_change", args=[self.page.pk])
        cache.clear()
        self.addCleanup(cache.clear)

    def test_admin_can_edit_copy_without_reassigning_the_fixed_route(self):
        response = self.client.get(reverse("admin:cms_apppagecontent_changelist"))
        self.assertContains(response, "/news")
        self.assertEqual(str(self.page), "News (/news)")
        form = self.client.get(self.url)
        self.assertNotContains(form, 'name="route"')
        self.assertContains(form, 'name="empty_message"')
        self.assertNotContains(form, 'name="section_note"')
        self.assertContains(self.client.get(reverse("admin:cms_apppagecontent_add")), 'name="route"')
        self.assertEqual(self.client.get("/layout/").json()["site"]["app_pages"]["/news"]["title"], "News")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.url,
                {
                    "route": "/account",
                    "title": "Campus news",
                    "intro": "This week",
                    "meta_description": "Highlights",
                    "empty_message": "More news soon.",
                },
            )
        self.assertEqual(response.status_code, 302)
        self.page.refresh_from_db()
        self.assertEqual(self.page.route, "/news")
        self.assertEqual(
            self.client.get("/layout/").json()["site"]["app_pages"]["/news"],
            {
                "title": "Campus news",
                "intro": "This week",
                "meta_description": "Highlights",
                "empty_message": "More news soon.",
            },
        )

    def test_section_controls_are_specific_to_the_selected_page(self):
        for route, visible, hidden in [
            ("/all-projects", "search_placeholder", "section_heading"),
            ("/presenting-teams", "empty_heading", "section_intro"),
            ("/schedule", "section_heading", "search_placeholder"),
            ("/subscribe", "section_note", "empty_message"),
        ]:
            with self.subTest(route=route):
                page, _ = AppPageContent.objects.get_or_create(route=route, defaults={"title": "Content"})
                url = reverse("admin:cms_apppagecontent_change", args=[page.pk])
                response = self.client.get(url)
                self.assertContains(response, f'name="{visible}"')
                self.assertNotContains(response, f'name="{hidden}"')
