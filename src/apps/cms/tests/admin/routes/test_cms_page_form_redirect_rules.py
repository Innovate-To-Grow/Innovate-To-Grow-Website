"""CMS page admin form: when "keep previous URL as redirect" may be combined with a rename."""

from django.core.cache import cache
from django.forms.models import model_to_dict
from django.test import TestCase

from apps.cms.admin.cms.cms_page.form import CMSPageAdminForm
from apps.cms.models import CMSPage

KEEP = "keep_previous_url_as_redirect"


class CMSPageFormRedirectRuleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.page = CMSPage.objects.create(slug="guide", route="/guide", title="Guide", status="published")

    def form(self, page=None, **changes):
        page = page or self.page
        data = {key: value for key, value in model_to_dict(page).items() if value is not None}
        data.update(changes)
        return CMSPageAdminForm(data=data, instance=page)

    def test_rename_of_a_published_page_may_keep_the_old_url(self):
        form = self.form(route="/new-guide", **{KEEP: "on"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["route"], "/new-guide")

    def test_unpublishing_while_keeping_the_old_url_is_refused(self):
        form = self.form(route="/new-guide", status="draft", **{KEEP: "on"})
        self.assertFalse(form.is_valid())
        self.assertEqual(
            form.errors[KEEP], ["The renamed destination must remain published to create an active redirect."]
        )

    def test_the_site_root_cannot_become_a_redirect_source(self):
        CMSPage.objects.filter(route="/").delete()
        home = CMSPage.objects.create(slug="home", route="/", title="Home", status="published")
        form = self.form(home, route="/home", **{KEEP: "on"})
        self.assertFalse(form.is_valid())
        self.assertIn("The site root cannot be a redirect source.", form.errors[KEEP][0])

    def test_rules_do_not_apply_without_a_rename_or_without_the_option(self):
        self.assertTrue(self.form(status="draft", **{KEEP: "on"}).is_valid())
        self.assertTrue(self.form(route="/new-guide", status="draft").is_valid())

    def test_new_pages_skip_the_redirect_rules(self):
        page = CMSPage(slug="fresh", route="/fresh", title="Fresh", status="draft")
        form = CMSPageAdminForm(data={**model_to_dict(page), "id": "", KEEP: "on"}, instance=page)
        form.is_valid()
        self.assertNotIn(KEEP, form.errors)

    def test_conflicting_route_is_reported_on_the_route_field(self):
        CMSPage.objects.create(slug="taken", route="/taken", title="Taken", status="published")
        form = self.form(route="/taken")
        self.assertFalse(form.is_valid())
        self.assertIn("route", form.errors)
