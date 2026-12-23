"""Restoring a revision on the CSS History admin waits for the typed word while ``ADMIN_REQUIRE_CONFIRMATION`` is on (as
in production), like any other admin's list action: the live custom CSS is what every visitor's page loads. The page
itself stays read-only."""

from django.contrib.admin import helpers
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.authn.models import Member
from apps.cms.models import CustomCssRevision, SiteSettings
from apps.cms.services.styles.revisions import record_custom_css

CHANGELIST = "/admin/cms/customcssrevision/"
CONFIRM_URL = f"{CHANGELIST}confirm-action/"
PENDING_ACTION = "_admin_pending_action_cms_customcssrevision"
PENDING_CHANGE = "_admin_pending_change_cms_customcssrevision"
OLD, NEW = ".old { color: red; }", ".new { color: blue; }"


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class RestoreCssConfirmationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = Member.objects.create_superuser(password="testpass123", first_name="Theme", last_name="Admin")
        self.client.force_login(self.admin)
        self.site_settings = SiteSettings.load()
        for css in (OLD, NEW):
            self.site_settings.custom_css = css
            self.site_settings.save()
            record_custom_css(self.site_settings, self.admin)
        self.old = CustomCssRevision.objects.get(css=OLD)

    def choose_restore(self, *revisions):
        return self.client.post(
            CHANGELIST,
            {
                "action": "restore_revision",
                "index": "0",
                "select_across": "0",
                helpers.ACTION_CHECKBOX_NAME: [str(revision.pk) for revision in revisions],
            },
        )

    def confirm(self, word):
        token = self.client.session[PENDING_ACTION]["token"]
        return self.client.post(CONFIRM_URL, {"confirmation_word": word, "token": token}, follow=True)

    def assert_live_css(self, css, revisions):
        self.assertEqual(SiteSettings.load().custom_css, css)
        self.assertEqual(CustomCssRevision.objects.count(), revisions)

    def test_choosing_restore_holds_it_for_the_typed_word(self):
        response = self.choose_restore(self.old)

        self.assertRedirects(response, CONFIRM_URL, fetch_redirect_response=False)
        self.assert_live_css(NEW, 2)
        page = self.client.get(CONFIRM_URL)
        self.assertContains(page, "Restore the selected revision as the live custom CSS")
        self.assertContains(page, '<strong>"Custom CSS revision"</strong>')

    def test_without_the_word_nothing_is_restored(self):
        self.choose_restore(self.old)

        for word in ("", "restore", "css"):
            with self.subTest(word=word):
                response = self.confirm(word)

                self.assertContains(response, "Please type")
                self.assert_live_css(NEW, 2)
        self.assertIn(PENDING_ACTION, self.client.session)  # still waiting: the right word still works

    def test_the_word_restores_the_revision_and_keeps_the_restore_as_a_revision(self):
        self.choose_restore(self.old)

        response = self.confirm("custom css revision")  # capitals do not matter, as elsewhere

        self.assert_live_css(OLD, 3)
        self.assertTrue(any(str(m).startswith("Restored the custom CSS") for m in get_messages(response.wsgi_request)))
        self.assertNotIn(PENDING_ACTION, self.client.session)

    def test_the_word_does_not_lift_the_one_revision_rule(self):
        self.choose_restore(*CustomCssRevision.objects.all())

        response = self.confirm("Custom CSS revision")

        self.assertIn("Select exactly one revision to restore.", [str(m) for m in get_messages(response.wsgi_request)])
        self.assert_live_css(NEW, 2)

    def test_the_page_stays_read_only(self):
        for suffix in ("delete/", "change/"):
            with self.subTest(page=suffix):
                response = self.client.post(f"{CHANGELIST}{self.old.pk}/{suffix}", {"post": "yes"})

                self.assertEqual(response.status_code, 403)  # Django's own refusal, not a confirmation page
        self.assertEqual(self.client.get(reverse("admin:cms_customcssrevision_changelist")).status_code, 200)
        self.assert_live_css(NEW, 2)
        self.assertNotIn(PENDING_CHANGE, self.client.session)
