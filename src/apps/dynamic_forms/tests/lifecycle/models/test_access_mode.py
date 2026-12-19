"""The access mode is not versioned, so a form stays Login Required or Restricted while its PUBLISHED version needs a
signed-in respondent (account-linked questions, one response per account, save and resume, response editing)."""

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.dynamic_forms.models import DynamicForm
from apps.dynamic_forms.services.lifecycle import publish, save_draft
from apps.dynamic_forms.services.lifecycle.rules import member_only_features
from apps.dynamic_forms.tests.helpers import make_admin, make_form, publish_form, question, sample_items

PROFILE_NAME = question(
    "q_name",
    "full_name",
    "Your name",
    source="member_profile",
    account={"profile_field": "full_name", "allow_inline_edit": True},
)
MEMBER_SETTINGS = {
    "submission_limit": {"mode": "one_per_account", "field_id": None},
    "allow_save_resume": True,
    "allow_response_editing": True,
}


class PublishedVersionAccessModeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.form = make_form(
            owner=self.admin, access_mode="login_required", items=[PROFILE_NAME], settings=MEMBER_SETTINGS
        )
        publish_form(self.form, self.admin)

    def test_the_form_cannot_become_public_while_the_live_version_needs_members(self):
        self.form.access_mode = "public"
        with self.assertRaises(ValidationError) as caught:
            self.form.full_clean()
        message = caught.exception.message_dict["access_mode"][0]
        for feature in ("account-linked questions", "one response per account", "save and resume", "response editing"):
            self.assertIn(feature, message)
        self.form.access_mode = "restricted"
        self.form.allowed_email_domains = ["ucmerced.edu"]
        self.form.full_clean()

    def test_publishing_a_version_without_them_allows_public_access(self):
        save_draft(
            self.form, items=sample_items(), settings={}, expected_revision=self.form.draft_revision, actor=self.admin
        )
        publish_form(self.form, self.admin)
        self.assertEqual(member_only_features(self.form), [])
        self.form.access_mode = "public"
        self.form.full_clean()

    def test_publish_itself_is_not_blocked_by_the_version_it_replaces(self):
        # A legacy row: public access over a member-only live version. Publishing a fixed draft repairs it.
        DynamicForm.objects.filter(pk=self.form.pk).update(
            access_mode="public", draft_schema={"items": sample_items()}, draft_settings={}
        )
        self.form.refresh_from_db()
        version = publish(self.form, self.admin, expected_revision=None)
        self.assertEqual(version.number, 2)
        self.form.full_clean()

    def test_unpublished_forms_need_no_lookup(self):
        draft = make_form(items=[PROFILE_NAME])
        with self.assertNumQueries(0):
            self.assertEqual(member_only_features(draft), [])
