"""A typed bulk-action confirmation that is submitted twice runs the action once."""

from django.contrib.admin import helpers
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.authn.models import Member
from apps.projects.models import Semester

SESSION_KEY = "_admin_pending_action_projects_semester"


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class ConfirmDoubleSubmitTest(TestCase):
    def setUp(self):
        cache.clear()
        admin = Member.objects.create_superuser(password="testpass123", first_name="A", last_name="B")
        self.client.force_login(admin)

    def test_second_submit_with_same_token_does_not_rerun(self):
        semester = Semester.objects.create(year=2025, season=1, is_published=False)
        self.client.post(
            reverse("admin:projects_semester_changelist"),
            {
                "action": "publish_selected",
                "index": "0",
                "select_across": "0",
                helpers.ACTION_CHECKBOX_NAME: [str(semester.pk)],
            },
        )
        token = self.client.session[SESSION_KEY]["token"]
        url = reverse("admin:projects_semester_confirm_action")
        data = {"confirmation_word": "semester", "token": token}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        semester.refresh_from_db()
        self.assertTrue(semester.is_published)

        semester.is_published = False
        semester.save()
        # A second tab / double click still holds the stale session snapshot: put the slot back to replay it.
        session = self.client.session
        session[SESSION_KEY] = {
            "token": token,
            "action_name": "publish_selected",
            "action_description": "Publish",
            "selected_pks": [str(semester.pk)],
            "select_across": False,
            "queryset_pks": [str(semester.pk)],
            "item_count": 1,
            "post_data": {},
            "return_url": reverse("admin:projects_semester_changelist"),
        }
        session.save()
        self.client.post(url, data)
        semester.refresh_from_db()
        self.assertFalse(semester.is_published)
