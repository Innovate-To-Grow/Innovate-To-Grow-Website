"""Unit checks of the submission helpers' defensive paths (shapes the API serializers already refuse)."""

from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.services.submissions.answers.context import AnswerContext, FieldProblem
from apps.dynamic_forms.services.submissions.answers.files import total_problem
from apps.dynamic_forms.services.submissions.answers.profile import account_answer
from apps.dynamic_forms.services.submissions.answers.validate import validate_answers
from apps.dynamic_forms.services.submissions.common.errors import FormApiError
from apps.dynamic_forms.services.submissions.common.gate import NOT_ELIGIBLE_DEFAULT, eligibility, restricted_detail
from apps.dynamic_forms.services.submissions.common.principal import Principal
from apps.dynamic_forms.services.submissions.common.results import limit_key
from apps.dynamic_forms.services.submissions.common.versions import version_settings
from apps.dynamic_forms.services.submissions.flows.drafts import clean_draft_answers
from apps.dynamic_forms.services.submissions.flows.submit import save_new
from apps.dynamic_forms.tests.api.support import account_question
from apps.dynamic_forms.tests.helpers import make_form, make_member, make_published_form, question

GUEST = Principal(member=None, ref="guest")


class HelperTests(SimpleTestCase):
    def test_restricted_details_name_the_domains(self):
        self.assertEqual(restricted_detail([]), NOT_ELIGIBLE_DEFAULT)
        self.assertIn("@a.edu or @b.edu", restricted_detail(["a.edu", "b.edu"]))
        self.assertIn("@a.edu, @b.edu or @c.edu", restricted_detail(["a.edu", "b.edu", "c.edu"]))

    def test_limit_keys(self):
        email = {"submission_limit": {"mode": "one_per_email", "field_id": "q"}}
        self.assertIsNone(limit_key(email, member=None, values={"q": ""}))
        self.assertIsNone(limit_key(email, member=None, values={}))
        self.assertIsNone(limit_key({"submission_limit": {"mode": "one_per_account"}}, member=None, values={}))
        self.assertIsNone(limit_key({"submission_limit": "bogus"}, member=None, values={}))
        self.assertEqual(
            limit_key(email, member=None, values={"q": "A@B.org"}),
            limit_key(email, member=None, values={"q": "a@b.org"}),
        )

    def test_version_settings_ignore_unknown_keys(self):
        settings = version_settings(SimpleNamespace(settings={"allow_save_resume": True, "retired_key": 1}))
        self.assertTrue(settings["allow_save_resume"])
        self.assertNotIn("retired_key", settings)
        self.assertIn("allow_save_resume", version_settings(SimpleNamespace(settings=None)))

    def test_the_form_total_is_checked_with_a_default(self):
        plan = SimpleNamespace(uploads=[SimpleNamespace(size=2 * 1024 * 1024)])
        self.assertIn("1 MB", total_problem(plan, {}))
        self.assertIsNone(total_problem(plan, {"max_total_upload_mb": 5}))

    def test_draft_answers_must_be_an_object_and_keep_name_parts(self):
        items = [question("q_name", "full_name", "Name"), question()]
        with self.assertRaises(FormApiError):
            clean_draft_answers(items, ["not", "an", "object"])
        cleaned = clean_draft_answers(items, {"q_name": {"first": "Ana", "last": "Lim"}, "q_title": {"first": 5}})
        self.assertEqual(cleaned, {"q_name": {"first": "Ana", "last": "Lim"}})


class AnswerUnitTests(TestCase):
    def context(self, items, principal=GUEST):
        form, version = make_published_form(items=items, access_mode="login_required")
        return AnswerContext(form=form, version=version, items=items, settings={}, principal=principal)

    def test_answers_must_be_an_object(self):
        with self.assertRaises(FormApiError) as caught:
            validate_answers(self.context([question()]), "text")
        self.assertEqual(caught.exception.code, "invalid_request")

    def test_non_string_keys_are_reported_together(self):
        with self.assertRaises(FormApiError) as caught:
            validate_answers(self.context([question()]), {5: "x", "q_title": "ok"})
        self.assertEqual(list(caught.exception.field_errors), ["__all__"])

    def test_account_answers_need_a_member_and_a_known_mapping(self):
        item = account_question("q_org", "organization", "Organization")
        with self.assertRaisesMessage(FieldProblem, "Sign in"):
            account_answer(self.context([item]), item, {"expected": ""})
        member = make_member(email="kim@example.com")
        broken = {**item, "account": {"profile_field": "unknown"}}
        ctx = self.context([item], Principal(member=member, ref="m"))
        with self.assertRaisesMessage(FieldProblem, "Reload the form"):
            account_answer(ctx, broken, {"expected": ""})

    def test_restricted_forms_without_domains_admit_nobody(self):
        form = make_form(access_mode="restricted", allowed_email_domains=[])
        self.assertEqual(eligibility(form, make_member(email="a@b.org"))[1], "not_eligible")
        self.assertEqual(eligibility(form, None)[2], NOT_ELIGIBLE_DEFAULT)

    def test_a_lost_unique_race_is_a_conflict(self):
        form, version = make_published_form(items=[question()])
        DynamicFormResponse.objects.create(form=form, version=version, status=ResponseStatus.SUBMITTED, number=1)
        duplicate = DynamicFormResponse(form=form, version=version, status=ResponseStatus.SUBMITTED, number=1)
        with self.assertRaises(FormApiError) as caught:
            save_new(duplicate)
        self.assertEqual((caught.exception.code, caught.exception.status), ("submission_conflict", 409))
        self.assertEqual(DynamicFormResponse.objects.count(), 1)
