from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema import ACCOUNT_LINK_MESSAGE, PROFILE_FIELD_MAP
from apps.dynamic_forms.tests.schema.support.factories import SchemaAssertions, question


class MemberProfileSourceTests(SchemaAssertions, SimpleTestCase):
    def test_every_allowed_pair_validates_on_signed_in_forms(self):
        for type_, profile_field in PROFILE_FIELD_MAP.items():
            for access_mode in ("login_required", "restricted"):
                with self.subTest(type=type_, access_mode=access_mode):
                    item = self.assertValid(
                        question(type_, source="member_profile", account={"profile_field": profile_field}),
                        access_mode=access_mode,
                    )
                    self.assertEqual(item["source"], "member_profile")
                    self.assertEqual(item["account"], {"profile_field": profile_field, "allow_inline_edit": True})

    def test_profile_field_is_filled_in_when_missing(self):
        item = self.assertValid(question("organization", source="member_profile"), access_mode="restricted")
        self.assertEqual(item["account"]["profile_field"], "organization")

    def test_public_forms_cannot_link_account_fields(self):
        item = question("first_name", source="member_profile")
        self.assertEqual(self.item_errors(item, access_mode="public"), [ACCOUNT_LINK_MESSAGE])
        self.assertEqual(ACCOUNT_LINK_MESSAGE, "Account-linked fields need Login Required or Restricted access.")

    def test_profile_field_must_match_the_type(self):
        item = question("first_name", source="member_profile", account={"profile_field": "organization"})
        self.assertItemError(item, "only be linked to the account's first name", access_mode="login_required")

    def test_types_without_a_profile_mapping_cannot_use_member_profile(self):
        for type_ in ("short_text", "url", "number"):
            with self.subTest(type=type_):
                self.assertItemError(question(type_, source="member_profile"), "cannot be filled from the account")

    def test_invalid_source_and_account_objects(self):
        self.assertItemError(question(source="cookie"), "entered by the respondent or filled from the account")
        self.assertItemError(question(account="first_name"), "Account settings must be an object.")
        self.assertItemError(
            question(account={"profile_field": None, "write_to": "is_staff"}), 'Unknown account setting "write_to"'
        )
        self.assertItemError(question(account={"allow_inline_edit": "yes"}), "Allow inline edit must be true or false.")

    def test_user_input_drops_any_profile_field(self):
        item = self.assertValid(question("email", account={"profile_field": "email", "allow_inline_edit": False}))
        self.assertEqual(item["account"], {"profile_field": None, "allow_inline_edit": False})

    def test_placeholder_and_default_are_ignored_for_member_profile(self):
        item = self.assertValid(
            question("first_name", source="member_profile", placeholder="First"), access_mode="login_required"
        )
        self.assertEqual(item["placeholder"], "")
        self.assertIsNone(item["default"])


class VerificationSettingTests(SchemaAssertions, SimpleTestCase):
    def test_email_and_phone_accept_verification(self):
        for type_ in ("email", "phone"):
            with self.subTest(type=type_):
                item = self.assertValid(
                    question(type_, verification={"mode": "required", "accept_account_verified": False})
                )
                self.assertEqual(item["verification"], {"mode": "required", "accept_account_verified": False})

    def test_verification_on_other_types_is_rejected(self):
        self.assertEqual(
            self.item_errors(question("short_text", verification={"mode": "required"})),
            ["Verification is only available for email and phone questions."],
        )
        self.assertEqual(
            self.assertValid(question("url", verification={"mode": "none"}))["verification"]["mode"], "none"
        )

    def test_invalid_verification_settings(self):
        self.assertItemError(
            question("email", verification={"mode": "sometimes"}), 'Verification must be "none" or "required".'
        )
        self.assertItemError(question("email", verification=["required"]), "Verification settings must be an object.")
        self.assertItemError(
            question("email", verification={"mode": "none", "code": "123456"}), 'Unknown verification setting "code"'
        )
        self.assertItemError(
            question("email", verification={"accept_account_verified": 1}),
            "Accept verified account contacts must be true or false.",
        )

    def test_member_profile_contacts_may_require_verification(self):
        item = self.assertValid(
            question("phone", source="member_profile", verification={"mode": "required"}), access_mode="login_required"
        )
        self.assertEqual(item["verification"]["mode"], "required")
