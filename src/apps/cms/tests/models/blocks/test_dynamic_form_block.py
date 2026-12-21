"""The dynamic_form block: cms checks its options, the registered extension checks the form reference."""

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from apps.cms.models import BLOCK_SCHEMAS, BLOCK_TYPE_CHOICES, BLOCK_TYPE_KEYS, CMSBlock, validate_block_data
from apps.cms.models.content.cms.block_types import normalize_block_data_for_storage
from apps.cms.models.content.cms.block_types.dynamic_form import validate_dynamic_form_block
from apps.cms.models.content.cms.block_types.extensions import (
    BlockExtension,
    extension_editor_context,
    get_block_extension,
    register_block_extension,
)
from apps.cms.tests.admin.block_extensions.fakes import FakeDynamicFormExtension, registered_extensions

DEFAULTS = {"show_title": True, "show_description": True, "width": "standard", "show_progress": True}


class DynamicFormBlockRegistrationTests(SimpleTestCase):
    def test_block_type_is_a_choice_with_a_schema(self):
        self.assertIn(("dynamic_form", "Dynamic Form"), BLOCK_TYPE_CHOICES)
        self.assertIn("dynamic_form", BLOCK_TYPE_KEYS)
        self.assertEqual(
            BLOCK_SCHEMAS["dynamic_form"],
            {"required": ["form_slug"], "optional": ["show_title", "show_description", "width", "show_progress"]},
        )
        self.assertIn(("dynamic_form", "Dynamic Form"), CMSBlock._meta.get_field("block_type").choices)

    def test_registry_registers_replaces_and_isolates_a_failing_editor_context(self):
        def broken(request):
            raise RuntimeError("boom")

        first = BlockExtension(block_type="dynamic_form", validate=lambda data: None, editor_context=broken)
        other = BlockExtension(block_type="other", validate=lambda data: None, editor_context=lambda r: {"ok": 1})
        without_context = BlockExtension(block_type="plain", validate=lambda data: None)
        with registered_extensions():
            register_block_extension(first)
            register_block_extension(first)
            register_block_extension(other)
            register_block_extension(without_context)
            self.assertIs(get_block_extension("dynamic_form"), first)
            with self.assertLogs("apps.cms.models.content.cms.block_types.extensions", "ERROR"):
                self.assertEqual(extension_editor_context(None), {"other": {"ok": 1}})
        self.assertIsNot(get_block_extension("dynamic_form"), first)


class DynamicFormBlockValidationTests(SimpleTestCase):
    def setUp(self):
        self.fake = FakeDynamicFormExtension(slugs={"apply", "team-signup"})
        self.enterContext(registered_extensions(self.fake.extension))

    def assertInvalid(self, data, message):
        with self.assertRaises(ValidationError) as caught:
            validate_block_data("dynamic_form", data)
        self.assertIn(message, " ".join(caught.exception.messages))

    def test_known_form_passes_and_the_extension_sees_the_canonical_data(self):
        validate_block_data("dynamic_form", {"form_slug": "  Apply ", "width": "wide", "preview_definition": {}})
        validate_block_data("dynamic_form", {"form_slug": "team-signup", "show_title": False, "show_progress": True})

        self.assertEqual(
            self.fake.validated,
            [
                {**DEFAULTS, "form_slug": "apply", "width": "wide"},
                {**DEFAULTS, "form_slug": "team-signup", "show_title": False},
            ],
        )

    def test_missing_or_blank_slug_is_rejected(self):
        self.assertInvalid({}, "requires field 'form_slug'")
        self.assertInvalid({"form_slug": "   "}, "requires a form")
        self.assertInvalid({"form_slug": None}, "create it under CMS > Dynamic Forms first")
        self.assertEqual(self.fake.validated, [])

    def test_malformed_slugs_are_rejected_before_the_lookup(self):
        self.assertInvalid({"form_slug": 42}, "'form_slug' must be text")
        self.assertInvalid({"form_slug": "apply now"}, "is not a form slug")
        self.assertInvalid({"form_slug": "a" * 81}, "is not a form slug")
        self.assertInvalid({"form_slug": "-apply"}, "starting with a letter or number")
        self.assertInvalid({"form_slug": "_apply"}, "is not a form slug")
        self.assertEqual(self.fake.validated, [])

    def test_unknown_form_gets_the_extensions_actionable_message(self):
        self.assertInvalid(
            {"form_slug": "missing-form"},
            "No dynamic form found with slug 'missing-form'. Create it under CMS > Dynamic Forms first",
        )

    def test_option_types_are_checked(self):
        self.assertInvalid({"form_slug": "apply", "show_title": "yes"}, "'show_title' must be true or false")
        self.assertInvalid({"form_slug": "apply", "show_progress": 1}, "'show_progress' must be true or false")
        self.assertInvalid({"form_slug": "apply", "width": "full"}, "'width' must be one of narrow, standard, wide")
        # Non-object data is refused before any key check, also when it "contains" the required key, so it never
        # reaches the extension; the block's own guard still refuses it for a direct caller.
        self.assertInvalid(["apply"], "data must be a JSON object, not a list")
        self.assertInvalid(["form_slug"], "data must be a JSON object, not a list")
        with self.assertRaisesMessage(ValidationError, "block data must be an object"):
            validate_dynamic_form_block(["form_slug"])
        self.assertEqual(self.fake.validated, [])

    def test_without_a_registered_extension_the_block_is_unavailable(self):
        with registered_extensions():
            self.assertInvalid({"form_slug": "apply"}, "Dynamic forms are not available on this site.")

    def test_model_clean_validates_and_normalizes(self):
        block = CMSBlock(block_type="dynamic_form", sort_order=0, data={"form_slug": "TEAM-SIGNUP", "extra": 1})
        block.clean()
        self.assertEqual(block.data, {**DEFAULTS, "form_slug": "team-signup"})


class DynamicFormBlockNormalizationTests(SimpleTestCase):
    def normalize(self, data):
        return normalize_block_data_for_storage("dynamic_form", data)

    def test_keeps_known_keys_only_and_fills_defaults(self):
        with registered_extensions(FakeDynamicFormExtension().extension):
            normalized = self.normalize(
                {"form_slug": " Apply ", "show_title": False, "preview_definition": {"items": []}, "answers": {}}
            )
        self.assertEqual(normalized, {**DEFAULTS, "form_slug": "apply", "show_title": False})

    def test_malformed_values_fall_back_to_defaults_without_raising(self):
        with registered_extensions():
            self.assertEqual(
                self.normalize({"form_slug": ["x"], "show_title": "no", "width": {"a": 1}, "show_progress": None}),
                {**DEFAULTS, "form_slug": ""},
            )
            self.assertEqual(self.normalize("not an object"), "not an object")
            self.assertIsNone(self.normalize(None))

    def test_the_extension_normalizes_after_cms(self):
        seen = []

        def normalize(data):
            seen.append(dict(data))
            return {**data, "form_slug": data["form_slug"].replace("_", "-")}

        with registered_extensions(FakeDynamicFormExtension(normalize=normalize).extension):
            self.assertEqual(self.normalize({"form_slug": "TEAM_SIGNUP"})["form_slug"], "team-signup")
        self.assertEqual(seen, [{**DEFAULTS, "form_slug": "team_signup"}])

    def test_a_failing_or_odd_extension_normalizer_keeps_the_cms_result(self):
        def broken(data):
            raise KeyError("form_slug")

        expected = {**DEFAULTS, "form_slug": "apply"}
        with registered_extensions(with_normalizer(broken)), self.assertLogs(level="ERROR"):
            self.assertEqual(self.normalize({"form_slug": "apply"}), expected)
        with registered_extensions(with_normalizer(lambda data: "oops")):
            self.assertEqual(self.normalize({"form_slug": "apply"}), expected)


def with_normalizer(normalize):
    return FakeDynamicFormExtension(normalize=normalize).extension
