from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema import DEFAULT_SETTINGS, SchemaError, default_settings, validate_settings
from apps.dynamic_forms.tests.schema.support.factories import normalized

LOGIN_MESSAGE = "This option needs Login Required or Restricted access."


def limit_items():
    return [
        normalized("email", item_id="q_email", required=True, verification={"mode": "required"}),
        normalized("phone", item_id="q_phone", required=True, verification={"mode": "required"}),
        normalized("email", item_id="q_optional", verification={"mode": "required"}),
        normalized("email", item_id="q_unverified", required=True),
    ]


class SettingsTests(SimpleTestCase):
    def errors(self, settings, *, items=(), access_mode="public"):
        with self.assertRaises(SchemaError) as ctx:
            validate_settings(settings, items=list(items), access_mode=access_mode)
        return ctx.exception.errors

    def test_defaults(self):
        self.assertEqual(validate_settings(None, items=[]), DEFAULT_SETTINGS)
        self.assertEqual(validate_settings({}, items=[]), default_settings())
        fresh = default_settings()
        fresh["confirmation"]["message"] = "changed"
        self.assertNotEqual(DEFAULT_SETTINGS["confirmation"]["message"], "changed")

    def test_shape_errors(self):
        self.assertEqual(self.errors(["x"]), {"__all__": ["The settings must be an object."]})
        self.assertEqual(self.errors({"webhook_url": "https://x"}), {"webhook_url": ["Unknown setting."]})
        self.assertEqual(
            self.errors({"submission_limit": "multiple"}), {"submission_limit": ["These settings must be an object."]}
        )
        errors = self.errors({"confirmation": {"type": "message", "html": "<b>"}})
        self.assertEqual(errors, {"confirmation": ['Unknown setting "html".']})

    def test_one_per_account_needs_login(self):
        settings = {"submission_limit": {"mode": "one_per_account", "field_id": "q_email"}}
        self.assertEqual(self.errors(settings), {"submission_limit": [LOGIN_MESSAGE]})
        result = validate_settings(settings, items=[], access_mode="login_required")
        self.assertEqual(result["submission_limit"], {"mode": "one_per_account", "field_id": None})

    def test_limit_by_verified_email_or_phone(self):
        items = limit_items()
        for mode, field_id in (("one_per_email", "q_email"), ("one_per_phone", "q_phone")):
            with self.subTest(mode=mode):
                settings = {"submission_limit": {"mode": mode, "field_id": field_id}}
                self.assertEqual(
                    validate_settings(settings, items=items)["submission_limit"], {"mode": mode, "field_id": field_id}
                )

    def test_limit_field_must_be_a_required_verified_question_of_the_right_type(self):
        items = limit_items()
        cases = [
            ("one_per_email", None, "Choose the email question that identifies each respondent."),
            ("one_per_email", "q_missing", "Choose the email question that identifies each respondent."),
            ("one_per_email", "q_phone", "Choose the email question that identifies each respondent."),
            ("one_per_phone", "q_email", "Choose the phone question that identifies each respondent."),
            ("one_per_email", "q_optional", "The email question used for the limit must be required and verified."),
            ("one_per_email", "q_unverified", "The email question used for the limit must be required and verified."),
        ]
        for mode, field_id, message in cases:
            with self.subTest(field_id=field_id):
                settings = {"submission_limit": {"mode": mode, "field_id": field_id}}
                self.assertEqual(self.errors(settings, items=items), {"submission_limit": [message]})

    def test_limit_mode_and_multiple(self):
        self.assertEqual(
            self.errors({"submission_limit": {"mode": "one_per_ip"}}),
            {"submission_limit": ["Choose a valid submission limit."]},
        )
        result = validate_settings(
            {"submission_limit": {"mode": "multiple", "field_id": "q_email"}}, items=limit_items()
        )
        self.assertEqual(result["submission_limit"], {"mode": "multiple", "field_id": None})

    def test_confirmation_message(self):
        result = validate_settings({"confirmation": {"message": "  Thanks!\nSee you soon. "}}, items=[])
        self.assertEqual(
            result["confirmation"], {"type": "message", "message": "Thanks!\nSee you soon.", "redirect_url": ""}
        )
        blank = validate_settings({"confirmation": {"type": "message", "message": ""}}, items=[])
        self.assertEqual(blank["confirmation"]["message"], "Thank you! Your response has been recorded.")
        errors = self.errors({"confirmation": {"message": "<script>x</script>"}})
        self.assertEqual(errors, {"confirmation": ["HTML is not allowed here; use plain text."]})
        self.assertEqual(
            self.errors({"confirmation": {"type": "popup"}}), {"confirmation": ["Choose a message or a redirect."]}
        )

    def test_redirects(self):
        for url in ("/thank-you", "https://example.com/thanks?x=1"):
            with self.subTest(url=url):
                result = validate_settings({"confirmation": {"type": "redirect", "redirect_url": url}}, items=[])
                self.assertEqual(result["confirmation"]["redirect_url"], url)
        for url in ("//evil.example", "/\\evil.example", "http://example.com", "javascript:alert(1)", "evil.example"):
            with self.subTest(url=url):
                errors = self.errors({"confirmation": {"type": "redirect", "redirect_url": url}})
                self.assertEqual(list(errors), ["confirmation"])
        too_long = "/" + "a" * 500
        self.assertIn(
            "at most 500",
            self.errors({"confirmation": {"type": "redirect", "redirect_url": too_long}})["confirmation"][0],
        )
        missing = self.errors({"confirmation": {"type": "redirect", "redirect_url": ""}})
        self.assertEqual(missing, {"confirmation": ["Enter the URL to redirect respondents to."]})

    def test_save_resume_and_editing_need_login(self):
        for key in ("allow_save_resume", "allow_response_editing"):
            with self.subTest(key=key):
                self.assertEqual(self.errors({key: True}), {key: [LOGIN_MESSAGE]})
                self.assertTrue(validate_settings({key: True}, items=[], access_mode="restricted")[key])
                self.assertFalse(validate_settings({key: False}, items=[])[key])
                self.assertEqual(self.errors({key: "yes"}), {key: ["Choose yes or no."]})

    def test_numeric_bounds(self):
        result = validate_settings({"edit_window_hours": 2160, "max_total_upload_mb": 1}, items=[])
        self.assertEqual((result["edit_window_hours"], result["max_total_upload_mb"]), (2160, 1))
        for key, bad in (
            ("edit_window_hours", 0),
            ("edit_window_hours", 2161),
            ("max_total_upload_mb", 101),
            ("max_total_upload_mb", True),
            ("edit_window_hours", 1.5),
        ):
            with self.subTest(key=key, value=bad):
                self.assertIn("Enter a whole number between", self.errors({key: bad})[key][0])
