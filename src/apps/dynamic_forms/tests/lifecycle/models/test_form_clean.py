"""DynamicForm.clean(): slug format and the slug rule, schedule order, restricted domains, response cap; and the
small rule helpers behind it."""

from datetime import timedelta

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.dynamic_forms.models import DynamicForm, DynamicFormVersion
from apps.dynamic_forms.services.lifecycle import LifecycleError, set_slug, slug_is_locked
from apps.dynamic_forms.services.lifecycle.rules import form_field_errors, normalize_domains, published_items
from apps.dynamic_forms.tests.helpers import make_admin, make_form, make_page, place_form, publish_form


class FormCleanTests(TestCase):
    def setUp(self):
        cache.clear()

    def errors(self, form):
        with self.assertRaises(ValidationError) as caught:
            form.full_clean()
        return caught.exception.message_dict

    def test_a_new_form_is_valid_and_its_slug_is_normalized(self):
        form = DynamicForm(slug="  Project-Proposal ", title="Project Proposal")
        form.full_clean()
        self.assertEqual(form.slug, "project-proposal")

    def test_slugs_must_be_lower_case_words_and_hyphens(self):
        for slug in ("project_proposal", "-lead", "a--b", "x" * 81):
            with self.subTest(slug=slug):
                self.assertIn("slug", self.errors(DynamicForm(slug=slug, title="T")))

    def test_the_closing_time_must_follow_the_opening_time(self):
        now = timezone.now()
        form = DynamicForm(slug="timed", title="T", opens_at=now, closes_at=now - timedelta(hours=1))
        self.assertEqual(self.errors(form)["closes_at"], ["The closing time must be after the opening time."])

    def test_restricted_forms_need_valid_domains(self):
        form = DynamicForm(slug="restricted", title="T", access_mode="restricted")
        self.assertIn("allowed_email_domains", self.errors(form))
        form.allowed_email_domains = ["not a domain"]
        self.assertIn("is not a valid email domain", self.errors(form)["allowed_email_domains"][0])
        form.allowed_email_domains = "@UCMerced.edu, ucmerced.edu  example.org"
        form.full_clean()
        self.assertEqual(form.allowed_email_domains, ["ucmerced.edu", "example.org"])

    def test_domains_must_be_a_short_list(self):
        form = DynamicForm(slug="many", title="T", allowed_email_domains=[f"d{n}.edu" for n in range(21)])
        self.assertIn("at most 20", self.errors(form)["allowed_email_domains"][0])
        form.allowed_email_domains = {"x": 1}
        self.assertEqual(self.errors(form)["allowed_email_domains"], ["Enter a list of email domains."])

    def test_the_response_cap_is_at_least_one(self):
        form = DynamicForm(slug="capped", title="T", max_responses=0)
        self.assertIn("max_responses", self.errors(form))


class SlugRuleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.form = make_form(slug="proposal", owner=self.admin)

    def test_the_slug_is_editable_while_unpublished_and_unplaced(self):
        self.assertFalse(slug_is_locked(self.form))
        self.form.slug = "proposal-2027"
        self.form.full_clean()
        set_slug(self.form, "Proposal-2028", actor=self.admin)
        self.assertEqual(self.form.slug, "proposal-2028")

    def test_publishing_freezes_the_slug(self):
        publish_form(self.form, self.admin)
        self.assertTrue(slug_is_locked(self.form))
        self.form.slug = "renamed"
        with self.assertRaises(ValidationError) as caught:
            self.form.full_clean()
        self.assertIn("slug", caught.exception.message_dict)
        with self.assertRaises(LifecycleError) as error:
            set_slug(self.form, "renamed", actor=self.admin)
        self.assertEqual(error.exception.code, "slug_locked")

    def test_a_cms_block_freezes_the_slug_even_on_a_draft_page(self):
        place_form(self.form, make_page(route="/draft-page", status="draft"))
        self.assertTrue(slug_is_locked(self.form))
        with self.assertRaises(LifecycleError):
            set_slug(self.form, "renamed", actor=self.admin)

    def test_set_slug_refuses_taken_and_malformed_slugs(self):
        make_form(slug="taken")
        with self.assertRaises(LifecycleError) as taken:
            set_slug(self.form, "taken", actor=self.admin)
        self.assertEqual(taken.exception.code, "slug_taken")
        with self.assertRaises(LifecycleError) as malformed:
            set_slug(self.form, "Not A Slug", actor=self.admin)
        self.assertEqual(malformed.exception.code, "invalid_slug")
        with self.assertRaises(LifecycleError):
            set_slug(self.form, "", actor=self.admin)

    def test_setting_the_same_slug_changes_nothing(self):
        set_slug(self.form, "proposal", actor=self.admin)
        self.assertEqual(self.form.slug, "proposal")

    def test_an_unsaved_form_is_never_locked(self):
        self.assertFalse(slug_is_locked(DynamicForm(slug="new", title="T")))


class RuleHelperTests(TestCase):
    def test_domain_lists_skip_blank_entries(self):
        self.assertEqual(normalize_domains(None), ([], []))
        self.assertEqual(normalize_domains(["", " @ ", None, "A.edu", "a.edu"]), (["a.edu"], []))

    def test_a_deleted_form_has_no_persisted_slug_to_protect(self):
        form = make_form(slug="gone")
        form.delete()
        self.assertIsNone(form.pk)
        self.assertFalse(slug_is_locked(form))
        self.assertEqual(form_field_errors(form), {})

    def test_published_items_keep_the_latest_wording_and_skip_junk(self):
        form = make_form(slug="history")
        first = {"id": "q_a", "type": "short_text", "label": "Old"}
        DynamicFormVersion.objects.create(form=form, number=1, schema={"items": [first, "junk", {"id": 5}]})
        DynamicFormVersion.objects.create(form=form, number=2, schema={"items": [{**first, "label": "New"}]})
        self.assertEqual([item["label"] for item in published_items(form)], ["New"])
