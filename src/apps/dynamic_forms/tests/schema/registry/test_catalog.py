from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema import (
    FIELD_TYPES,
    LAYOUT_TYPES,
    PROFILE_FIELD_MAP,
    PROFILE_MEMBER_ATTRS,
    QUESTION_TYPES,
    ConfigKey,
    FieldType,
    compatible_type_group,
    get_field_type,
    is_question,
    question_items,
    resolved_config,
)
from apps.dynamic_forms.services.schema.normalize import NORMALIZERS
from apps.dynamic_forms.services.schema.registry.base import CATEGORY_LABELS, CONFIG_KINDS, ordered, requires

EXPECTED_TYPES = {
    "text": [
        "short_text",
        "paragraph",
        "full_name",
        "first_name",
        "middle_name",
        "last_name",
        "organization",
        "job_title",
        "email",
        "phone",
        "url",
    ],
    "choice": ["number", "single_choice", "checkboxes", "dropdown", "yes_no", "rating", "linear_scale"],
    "temporal": ["date", "time", "datetime"],
    "other": ["file_upload", "consent"],
    "layout": ["section", "page_break", "heading", "description", "divider"],
}


class FieldRegistryTests(SimpleTestCase):
    def test_every_required_type_is_registered_in_its_category(self):
        for category, types in EXPECTED_TYPES.items():
            for type_ in types:
                with self.subTest(type=type_):
                    self.assertEqual(FIELD_TYPES[type_].category, category)
        self.assertEqual(len(FIELD_TYPES), sum(len(types) for types in EXPECTED_TYPES.values()))

    def test_layout_types_have_no_answer_and_questions_have_a_normalizer(self):
        self.assertEqual(LAYOUT_TYPES, frozenset(EXPECTED_TYPES["layout"]))
        self.assertEqual(QUESTION_TYPES, frozenset(NORMALIZERS))
        for type_ in LAYOUT_TYPES:
            self.assertTrue(FIELD_TYPES[type_].is_layout)
            self.assertEqual(FIELD_TYPES[type_].config_spec, ())

    def test_config_specs_use_known_kinds_and_categories(self):
        for field_type in FIELD_TYPES.values():
            self.assertIn(field_type.category, CATEGORY_LABELS)
            for spec in field_type.config_spec:
                with self.subTest(type=field_type.type, key=spec.key):
                    self.assertIn(spec.kind, CONFIG_KINDS)
                    if spec.kind in ("int", "number"):
                        self.assertIsNotNone(spec.min)
                        self.assertIsNotNone(spec.max)

    def test_profile_field_map_is_the_allowlist(self):
        self.assertEqual(
            dict(PROFILE_FIELD_MAP),
            {
                "first_name": "first_name",
                "middle_name": "middle_name",
                "last_name": "last_name",
                "full_name": "full_name",
                "organization": "organization",
                "job_title": "job_title",
                "email": "email",
                "phone": "phone",
            },
        )
        self.assertEqual(PROFILE_MEMBER_ATTRS["job_title"], "title")
        self.assertTrue(FIELD_TYPES["email"].supports_source)
        self.assertFalse(FIELD_TYPES["short_text"].supports_source)
        with self.assertRaises(TypeError):
            PROFILE_FIELD_MAP["url"] = "url"  # read-only mapping

    def test_only_email_and_phone_support_verification(self):
        verifiable = {type_ for type_, field_type in FIELD_TYPES.items() if field_type.supports_verification}
        self.assertEqual(verifiable, {"email", "phone"})

    def test_compatible_type_groups(self):
        expected = {
            "short_text": "text",
            "paragraph": "text",
            "first_name": "text",
            "organization": "text",
            "url": "text",
            "full_name": "name",
            "email": "email",
            "phone": "phone",
            "number": "number",
            "single_choice": "choice",
            "dropdown": "choice",
            "checkboxes": "choice",
            "rating": "scale",
            "linear_scale": "scale",
            "yes_no": "bool",
            "consent": "consent",
            "date": "date",
            "time": "time",
            "datetime": "datetime",
            "file_upload": "file",
            "heading": "layout",
        }
        for type_, group in expected.items():
            with self.subTest(type=type_):
                self.assertEqual(compatible_type_group(type_), group)
        self.assertEqual(compatible_type_group("retired_type"), "unknown:retired_type")

    def test_lookups(self):
        self.assertIs(get_field_type("email"), FIELD_TYPES["email"])
        self.assertIsNone(get_field_type(None))
        self.assertIsNone(get_field_type(["email"]))
        self.assertTrue(is_question({"type": "email"}))
        self.assertFalse(is_question({"type": "heading"}))
        self.assertFalse(is_question("email"))
        items = [{"id": "q_a", "type": "email"}, {"id": "l_a", "type": "divider"}, {"id": "x", "type": "nope"}]
        self.assertEqual(question_items(items), [items[0]])
        self.assertEqual(question_items(None), [])

    def test_resolved_config_fills_defaults(self):
        self.assertEqual(
            resolved_config({"type": "short_text", "config": {"max_length": 20, "min_length": None, "x": 1}}),
            {"min_length": None, "max_length": 20, "pattern": None},
        )
        self.assertEqual(resolved_config({"type": "rating", "config": "bad"}), {"max": 5})
        self.assertEqual(resolved_config({"type": "retired", "config": {"a": 1}}), {"a": 1})
        self.assertEqual(resolved_config({"type": "retired"}), {})
        defaults = FIELD_TYPES["file_upload"].config_defaults()
        defaults["allowed_types"].append("csv")  # a fresh list every time
        self.assertEqual(FIELD_TYPES["file_upload"].config_defaults()["allowed_types"], ["pdf", "docx", "png", "jpeg"])

    def test_field_type_helpers(self):
        field_type = FieldType(type="x", label="X", category="other", config_spec=(ConfigKey("a", "A", "bool"),))
        self.assertEqual(field_type.config_key("a").label, "A")
        self.assertIsNone(field_type.config_key("b"))
        self.assertFalse(field_type.is_layout)

    def test_check_helpers(self):
        check = ordered("low", "high", "bad order")
        self.assertEqual(check({"low": 2, "high": 1}), ["bad order"])
        self.assertEqual(check({"low": 1, "high": 2}), [])
        self.assertEqual(check({"low": None, "high": 2}), [])
        needs = requires("a", "b", "needs b")
        self.assertEqual(needs({"a": True, "b": False}), ["needs b"])
        self.assertEqual(needs({"a": True, "b": True}), [])
        self.assertEqual(needs({"a": False}), [])
