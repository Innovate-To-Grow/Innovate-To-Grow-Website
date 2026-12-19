import json

from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema import FIELD_TYPES, FieldType, builder_metadata
from apps.dynamic_forms.services.schema.registry.metadata import _field_type_entry

FIELD_TYPE_KEYS = {
    "type",
    "label",
    "category",
    "has_answer",
    "supports_placeholder",
    "supports_default",
    "supports_source",
    "profile_field",
    "supports_verification",
    "config",
}
BUILDER_KINDS = {
    "int",
    "number",
    "text",
    "textarea",
    "bool",
    "select",
    "options",
    "domains",
    "filetypes",
    "date",
    "time",
    "datetime",
}


class BuilderMetadataTests(SimpleTestCase):
    def setUp(self):
        self.metadata = builder_metadata()
        self.by_type = {entry["type"]: entry for entry in self.metadata["field_types"]}

    def test_metadata_is_json_serializable_and_lists_every_type(self):
        json.dumps(self.metadata)
        self.assertEqual(list(self.by_type), list(FIELD_TYPES))
        self.assertEqual(
            [c["key"] for c in self.metadata["categories"]], ["text", "choice", "temporal", "other", "layout"]
        )

    def test_every_field_type_has_the_contract_keys(self):
        for entry in self.metadata["field_types"]:
            with self.subTest(type=entry["type"]):
                self.assertLessEqual(FIELD_TYPE_KEYS, set(entry))
                self.assertTrue(entry["category_label"])
                for config in entry["config"]:
                    self.assertIn(config["kind"], BUILDER_KINDS)
                    self.assertLessEqual({"key", "label", "kind", "default", "help", "required"}, set(config))

    def test_config_entries_carry_bounds_defaults_and_choices(self):
        short_text = {c["key"]: c for c in self.by_type["short_text"]["config"]}
        self.assertEqual(short_text["max_length"], {**short_text["max_length"], "min": 1, "max": 500, "default": 300})
        self.assertEqual(short_text["pattern"]["choices"][0], {"value": None, "label": "Any text"})
        self.assertNotIn("min", short_text["pattern"])
        files = {c["key"]: c for c in self.by_type["file_upload"]["config"]}
        self.assertEqual(files["allowed_types"]["default"], ["pdf", "docx", "png", "jpeg"])
        self.assertEqual([c["value"] for c in files["allowed_types"]["choices"]][-1], "csv")
        consent = {c["key"]: c for c in self.by_type["consent"]["config"]}
        self.assertTrue(consent["statement"]["required"])
        self.assertEqual(consent["statement"]["max_length"], 2000)
        self.assertEqual(consent["link_url"]["format"], "link")
        options = self.by_type["checkboxes"]["config"][0]
        self.assertEqual((options["kind"], options["max_items"], options["required"]), ("options", 100, True))
        scale = {c["key"]: c for c in self.by_type["linear_scale"]["config"]}
        self.assertEqual([c["value"] for c in scale["min"]["choices"]], [0, 1])

    def test_profile_and_verification_flags(self):
        self.assertEqual(self.by_type["job_title"]["profile_field"], "job_title")
        self.assertEqual(self.by_type["job_title"]["profile_field_label"], "Job title")
        self.assertIsNone(self.by_type["url"]["profile_field"])
        self.assertIsNone(self.by_type["url"]["profile_field_label"])
        self.assertTrue(self.by_type["phone"]["supports_verification"])
        self.assertFalse(self.by_type["url"]["supports_verification"])
        self.assertEqual(len(self.metadata["profile_fields"]), 8)
        self.assertEqual(self.metadata["account_access_modes"], ["login_required", "restricted"])

    def test_layout_and_default_metadata(self):
        heading = self.by_type["heading"]
        self.assertFalse(heading["has_answer"])
        self.assertEqual(heading["layout_fields"], ["label", "text"])
        self.assertEqual(heading["required_layout_fields"], ["label"])
        self.assertEqual(self.by_type["divider"]["layout_fields"], [])
        self.assertEqual(self.by_type["checkboxes"]["default_kind"], "options")
        self.assertIsNone(self.by_type["datetime"]["default_kind"])
        self.assertFalse(self.by_type["datetime"]["supports_default"])

    def test_limits_and_patterns(self):
        self.assertEqual(self.metadata["limits"]["items"], 200)
        self.assertEqual(self.metadata["limits"]["option_label"], 200)
        self.assertEqual(self.metadata["patterns"]["item_id"], r"^[a-z][a-z0-9_]{2,39}$")
        self.assertEqual([s["value"] for s in self.metadata["sources"]], ["user_input", "member_profile"])
        self.assertEqual([m["value"] for m in self.metadata["verification_modes"]], ["none", "required"])

    def test_cross_field_checks_are_described(self):
        self.assertEqual(
            self.by_type["short_text"]["checks"],
            [
                {
                    "rule": "ordered",
                    "low": "min_length",
                    "high": "max_length",
                    "message": "Minimum length cannot be greater than maximum length.",
                }
            ],
        )
        self.assertEqual([c["rule"] for c in self.by_type["number"]["checks"]], ["ordered", "whole_bounds"])
        self.assertEqual(self.by_type["checkboxes"]["checks"][0]["rule"], "selection_limits")
        self.assertEqual(self.by_type["full_name"]["checks"][0]["needs"], "show_middle")
        self.assertEqual(
            self.by_type["consent"]["checks"][0], {**self.by_type["consent"]["checks"][0], "key": "link_label"}
        )
        self.assertEqual(self.by_type["email"]["checks"], [])

    def test_undescribed_checks_are_reported_as_custom(self):
        field_type = FieldType(type="x", label="X", category="other", checks=(lambda config: [],))
        self.assertEqual(_field_type_entry(field_type)["checks"], [{"rule": "custom"}])
        self.by_type["short_text"]["checks"][0]["low"] = "changed"
        self.assertEqual(builder_metadata()["field_types"][0]["checks"][0]["low"], "min_length")
