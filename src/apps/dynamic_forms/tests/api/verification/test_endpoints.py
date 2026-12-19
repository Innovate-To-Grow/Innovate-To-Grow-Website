"""``verification/send/`` and ``verification/verify/``: what is refused before anything is sent."""

from unittest.mock import patch

from django.test import override_settings

from apps.authn.models import EmailAuthChallenge
from apps.dynamic_forms.models import DynamicForm
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question, email_question
from apps.dynamic_forms.tests.helpers import make_member, question

ITEMS = [
    question(),
    email_question(required=True, config={"allowed_domains": ["ucmerced.edu"]}),
    email_question("q_plain", verify=False),
]


class SendRefusalTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(ITEMS)

    def assert_nothing_sent(self):
        self.assertFalse(EmailAuthChallenge.objects.exists())

    def test_only_verification_required_questions_take_codes(self):
        for field_id in ("q_plain", "q_title", "q_missing"):
            with self.subTest(field_id=field_id):
                response = self.send_code(self.form, self.version, field_id, "a@ucmerced.edu")
                self.assertEqual((response.status_code, response.data["code"]), (400, "invalid_request"))
        self.assert_nothing_sent()

    def test_destinations_must_pass_the_questions_own_rules(self):
        for destination, field_error in (("not-an-email", True), ("a@localhost", True), ("a@gmail.com", True)):
            with self.subTest(destination=destination):
                response = self.send_code(self.form, self.version, "q_email", destination)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], "invalid_destination")
                self.assertEqual(bool(response.data.get("field_errors")), field_error)
        self.assert_nothing_sent()

    def test_closed_stale_and_member_only_forms_refuse(self):
        body = {"version_id": "8b0d5f9e-9d4f-4cbe-8f8e-111111111111", "field_id": "q_email", "destination": "a@x.org"}
        stale = self.client.post(self.url(self.form, "verification/send/"), body, format="json")
        self.assertEqual((stale.status_code, stale.data["code"]), (409, "stale_version"))
        self.assertEqual(stale.data["version"]["id"], str(self.version.pk))
        DynamicForm.objects.filter(pk=self.form.pk).update(lifecycle_state="closed")
        self.assertEqual(
            self.send_code(self.form, self.version, "q_email", "a@ucmerced.edu").data["code"], "form_closed"
        )
        form, version = self.publish([email_question(required=True)], access_mode="login_required")
        self.assertEqual(self.send_code(form, version, "q_email", "a@example.com").data["code"], "login_required")
        self.assert_nothing_sent()

    def test_account_linked_contacts_accepting_account_verification_do_not_take_form_codes(self):
        verification = {"mode": "required", "accept_account_verified": True}
        items = [account_question("q_email", "email", "Email", verification=verification)]
        form, version = self.publish(items, access_mode="login_required")
        self.client.force_authenticate(make_member(email="m@example.com"))
        response = self.send_code(form, version, "q_email", "m@example.com")
        self.assertEqual((response.status_code, response.data["code"]), (400, "invalid_request"))

    def test_malformed_bodies_are_invalid_requests(self):
        response = self.client.post(self.url(self.form, "verification/send/"), {"field_id": "q_email"}, format="json")
        self.assertEqual((response.status_code, response.data["code"]), (400, "invalid_request"))
        response = self.check_code(self.form, self.version, "q_email", "a@ucmerced.edu", "nope", code="12")
        self.assertEqual((response.status_code, response.data["code"]), (400, "invalid_request"))

    @override_settings(SEND_VERIFICATION_TEST_AUTOSOLVE=False)
    def test_a_send_without_an_anti_abuse_proof_is_refused_by_the_guard(self):
        response = self.send_code(self.form, self.version, "q_email", "a@ucmerced.edu")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "verification_required")
        self.assert_nothing_sent()
        self.assertEqual(self.sent_email.call_count, 0)


class VerifyFailureTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(ITEMS)
        self.sent = self.send_code(self.form, self.version, "q_email", "a@ucmerced.edu")

    def test_wrong_codes_and_other_destinations_are_invalid(self):
        challenge_id = self.sent.data["challenge_id"]
        wrong = self.check_code(self.form, self.version, "q_email", "a@ucmerced.edu", challenge_id, code="000000")
        other = self.check_code(self.form, self.version, "q_email", "b@ucmerced.edu", challenge_id)
        for response in (wrong, other):
            self.assertEqual((response.status_code, response.data["code"]), (400, "verification_invalid"))
            self.assertNotIn("verification_token", response.data)

    def test_throttled_and_failing_checks_map_to_safe_errors(self):
        from apps.authn.services.email.challenges import AuthChallengeThrottled

        target = "apps.authn.services.email.challenges.verify_email_code_and_mint_token"
        challenge_id = self.sent.data["challenge_id"]
        with patch(target, side_effect=AuthChallengeThrottled("slow down")):
            throttled = self.check_code(self.form, self.version, "q_email", "a@ucmerced.edu", challenge_id)
        with (
            patch(target, side_effect=RuntimeError("db down: secret detail")),
            self.assertLogs("apps.dynamic_forms.services.verification.codes", "WARNING") as logs,
        ):
            failed = self.check_code(self.form, self.version, "q_email", "a@ucmerced.edu", challenge_id)
        self.assertEqual(
            logs.output,
            ["WARNING:apps.dynamic_forms.services.verification.codes:Dynamic form code check failed (RuntimeError)"],
        )
        self.assertEqual((throttled.status_code, throttled.data["code"]), (429, "verification_throttled"))
        self.assertEqual((failed.status_code, failed.data["code"]), (503, "verification_unavailable"))
        self.assertNotIn("secret", str(failed.data))
