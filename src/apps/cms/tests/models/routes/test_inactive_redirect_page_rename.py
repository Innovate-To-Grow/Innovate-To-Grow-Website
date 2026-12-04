"""Renaming an unpublished page that an inactive redirect targets retargets the redirect instead of failing."""

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.cms.admin.cms.cms_page.form import CMSPageAdminForm
from apps.cms.models import CMSPage, RouteRedirect


def _form_data(page, **overrides):
    data = {
        "slug": page.slug,
        "route": page.route,
        "title": page.title,
        "meta_description": "",
        "status": page.status,
        "page_css_class": "",
        "sort_order": 0,
    }
    data.update(overrides)
    return data


class InactiveRedirectPageRenameTests(TestCase):
    def setUp(self):
        cache.clear()
        self.page = CMSPage(slug="team", route="/team", title="Team", status="published")
        self.page.full_clean()
        self.page.save()
        # Redirects are created inactive by default, pending review.
        self.redirect = RouteRedirect(source_path="/old-team", destination_path="/team")
        self.redirect.full_clean()
        self.redirect.save()
        # Only active redirects block unpublishing the page.
        self.page.status = "draft"
        self.page.full_clean()
        self.page.save()

    def test_form_rename_of_a_draft_page_retargets_the_inactive_redirect(self):
        page = CMSPage.objects.get(pk=self.page.pk)
        form = CMSPageAdminForm(data=_form_data(page, route="/our-team"), instance=page)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

        self.assertEqual(CMSPage.objects.get(pk=page.pk).route, "/our-team")
        self.redirect.refresh_from_db()
        self.assertEqual(self.redirect.destination_path, "/our-team")
        self.assertFalse(self.redirect.is_active)

    def test_admin_rename_of_a_draft_page_redirects_back_to_the_changelist(self):
        admin = get_user_model().objects.create_superuser(password="testpass123", first_name="Page", last_name="Admin")
        self.client.force_login(admin)
        url = reverse("admin:cms_cmspage_change", args=[self.page.pk])
        response = self.client.post(url, {**_form_data(self.page, route="/our-team"), "_save": "Save"})

        self.assertEqual(response.status_code, 302)
        self.redirect.refresh_from_db()
        self.assertEqual(self.redirect.destination_path, "/our-team")

    def test_the_retargeted_redirect_cannot_be_activated_while_the_page_is_unpublished(self):
        self.redirect.destination_path = "/team"
        self.redirect.is_active = True
        with self.assertRaises(ValidationError) as caught:
            self.redirect.full_clean()
        self.assertIn("destination_path", caught.exception.message_dict)

    def test_an_inactive_redirect_to_a_draft_page_can_still_be_edited(self):
        self.redirect.notes = "Pending review of the team page move."
        self.redirect.full_clean()
        self.redirect.save()
        self.assertEqual(RouteRedirect.objects.get(pk=self.redirect.pk).notes, self.redirect.notes)

    def test_inactive_maintenance_still_needs_an_existing_destination(self):
        self.redirect.destination_path = "/no-such-page"
        with self.assertRaises(ValidationError) as caught:
            self.redirect.full_clean()
        self.assertIn("destination_path", caught.exception.message_dict)
