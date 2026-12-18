from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema import ConfigKey, FieldType
from apps.dynamic_forms.services.schema.validation.config import validate_config
from apps.dynamic_forms.tests.schema.support.factories import SchemaAssertions, options, question


class NumberConfigTests(SchemaAssertions, SimpleTestCase):
    def test_number_config(self):
        item = self.assertValid(question("number", config={"min": "-5", "max": 10.5, "decimal_places": 1}))
        self.assertEqual(item["config"], {"min": -5, "max": 10.5, "integer_only": False, "decimal_places": 1})
        defaults = self.assertValid(question("number"))["config"]
        self.assertEqual(defaults, {"min": None, "max": None, "integer_only": False, "decimal_places": 2})

    def test_number_bounds(self):
        self.assertItemError(question("number", config={"min": 5, "max": 1}), "Minimum cannot be greater than maximum.")
        self.assertItemError(question("number", config={"min": "abc"}), "Minimum must be a number between")
        self.assertItemError(question("number", config={"max": 1e16}), "Maximum must be a number between")
        self.assertItemError(question("number", config={"max": float("nan")}), "Maximum must be a number between")
        self.assertItemError(question("number", config={"decimal_places": 7}), "between 0 and 6")
        self.assertItemError(
            question("number", config={"integer_only": True, "min": 0.5}), "must be whole numbers when only whole"
        )
        self.assertValid(question("number", config={"integer_only": True, "min": 1, "max": 3.0}))

    def test_number_keys_with_narrower_bounds(self):
        spec = ConfigKey("ratio", "Ratio", "number", min=0, max=1)
        field_type = FieldType(type="custom", label="Custom", category="other", config_spec=(spec,))
        self.assertEqual(validate_config(field_type, {"ratio": "0.5"}), ({"ratio": 0.5}, []))
        self.assertEqual(
            validate_config(field_type, {"ratio": 2}), ({"ratio": None}, ["Ratio must be a number between 0 and 1."])
        )


class OptionsConfigTests(SchemaAssertions, SimpleTestCase):
    def test_options_are_required_for_choice_types(self):
        for type_ in ("single_choice", "dropdown", "checkboxes"):
            with self.subTest(type=type_):
                self.assertItemError(question(type_), "Add at least one option.")
                self.assertItemError(question(type_, config={"options": []}), "Add at least one option.")
                item = self.assertValid(question(type_, config={"options": options("Yes", "No")}))
                self.assertEqual(
                    item["config"]["options"], [{"id": "opt_0", "label": "Yes"}, {"id": "opt_1", "label": "No"}]
                )

    def test_option_ids_are_kept_and_must_be_valid_and_unique(self):
        item = self.assertValid(question("dropdown", config={"options": [{"id": "z_9", "label": " Zeta "}]}))
        self.assertEqual(item["config"]["options"], [{"id": "z_9", "label": "Zeta"}])
        for bad_id in ("Upper", "has-dash", "", "x" * 41, 5, None):
            with self.subTest(option_id=bad_id):
                config = {"options": [{"id": bad_id, "label": "A"}]}
                self.assertItemError(question("dropdown", config=config), "Option ids must be 1-40 lowercase")
        duplicate = {"options": [{"id": "a", "label": "A"}, {"id": "a", "label": "B"}]}
        self.assertItemError(question("dropdown", config=duplicate), 'The option id "a" is used more than once.')

    def test_option_labels(self):
        same_label = {"options": [{"id": "a", "label": "Yes"}, {"id": "b", "label": " yes"}]}
        self.assertItemError(question("single_choice", config=same_label), 'The option "yes" is listed more than once.')
        blank = {"options": [{"id": "a", "label": "  "}]}
        self.assertItemError(question("single_choice", config=blank), "Every option needs a label.")
        markup = {"options": [{"id": "a", "label": "<i>A</i>"}]}
        self.assertItemError(question("single_choice", config=markup), "HTML is not allowed here")
        long_label = {"options": [{"id": "a", "label": "x" * 201}]}
        self.assertItemError(
            question("single_choice", config=long_label), "Option label must be at most 200 characters."
        )

    def test_option_shape(self):
        self.assertItemError(question("dropdown", config={"options": "A,B"}), "Options must be a list.")
        self.assertItemError(question("dropdown", config={"options": ["A"]}), 'only an "id" and a "label"')
        extra = {"options": [{"id": "a", "label": "A", "value": "<x>"}]}
        self.assertItemError(question("dropdown", config=extra), 'only an "id" and a "label"')
        too_many = {"options": options(*[f"Option {index}" for index in range(101)])}
        self.assertItemError(question("dropdown", config=too_many), "Use at most 100 options.")
        self.assertValid(
            question("dropdown", config={"options": options(*[f"Option {index}" for index in range(100)])})
        )

    def test_checkbox_selection_limits(self):
        config = {"options": options("A", "B", "C"), "min_selections": 1, "max_selections": 3}
        self.assertEqual(self.assertValid(question("checkboxes", config=config))["config"]["max_selections"], 3)
        cases = [
            (
                {"min_selections": 3, "max_selections": 2},
                "Minimum selections cannot be greater than maximum selections.",
            ),
            ({"max_selections": 4}, "Selection limits cannot be greater than the number of options."),
            ({"min_selections": 4}, "Selection limits cannot be greater than the number of options."),
            ({"max_selections": 0}, "Maximum selections must be a whole number between 1 and 100."),
        ]
        for extra, message in cases:
            with self.subTest(extra=extra):
                self.assertItemError(
                    question("checkboxes", config={"options": options("A", "B", "C"), **extra}), message
                )


class ScaleConfigTests(SchemaAssertions, SimpleTestCase):
    def test_yes_no_has_no_config(self):
        self.assertEqual(self.assertValid(question("yes_no"))["config"], {})

    def test_rating(self):
        self.assertEqual(self.assertValid(question("rating"))["config"], {"max": 5})
        self.assertValid(question("rating", config={"max": 10}))
        self.assertItemError(
            question("rating", config={"max": 2}), "Highest rating must be a whole number between 3 and 10."
        )
        self.assertItemError(question("rating", config={"max": 11}), "between 3 and 10")

    def test_linear_scale(self):
        defaults = self.assertValid(question("linear_scale"))["config"]
        self.assertEqual(defaults, {"min": 1, "max": 5, "min_label": "", "max_label": ""})
        item = self.assertValid(
            question("linear_scale", config={"min": "0", "max": 10, "min_label": " Poor ", "max_label": "Great"})
        )
        self.assertEqual(item["config"], {"min": 0, "max": 10, "min_label": "Poor", "max_label": "Great"})
        self.assertItemError(
            question("linear_scale", config={"min": 2}), "Scale starts at: Choose one of the listed values."
        )
        self.assertItemError(question("linear_scale", config={"min": True}), "Choose one of the listed values.")
        self.assertItemError(question("linear_scale", config={"max": 1}), "between 2 and 10")
        self.assertItemError(question("linear_scale", config={"max_label": "x" * 61}), "at most 60 characters")
        self.assertItemError(question("linear_scale", config={"min_label": "<b>Low</b>"}), "HTML is not allowed here")
