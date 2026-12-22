from django.test import SimpleTestCase

from apps.dynamic_forms.tests.schema.support.factories import AnswerAssertions, normalized, options


class NumberAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_numbers(self):
        item = normalized("number")
        self.assertEqual(self.value(item, 3), 3)
        self.assertEqual(self.value(item, "2.50"), 2.5)
        self.assertEqual(self.value(item, 4.0), 4)
        self.assertIsNone(self.value(item, " "))
        for raw in (True, "abc", float("nan"), float("inf"), [1], {"value": 1}):
            with self.subTest(raw=raw):
                self.assertEqual(self.messages(item, raw), ["Enter a number."])

    def test_integer_only_and_decimal_places(self):
        whole = normalized("number", config={"integer_only": True})
        self.assertEqual(self.value(whole, "12"), 12)
        self.assertEqual(self.messages(whole, 1.5), ["Enter a whole number."])
        two = normalized("number")
        self.assertEqual(self.value(two, 1.25), 1.25)
        self.assertEqual(self.messages(two, "1.255"), ["Use at most 2 decimal places."])
        zero = normalized("number", config={"decimal_places": 0})
        self.assertEqual(self.messages(zero, 1.5), ["Enter a whole number."])

    def test_min_and_max(self):
        item = normalized("number", config={"min": -1.5, "max": 10})
        self.assertEqual(self.value(item, -1.5), -1.5)
        self.assertEqual(self.value(item, 10), 10)
        self.assertEqual(self.messages(item, -2), ["Enter a number greater than or equal to -1.5."])
        self.assertEqual(self.messages(item, 10.01), ["Enter a number less than or equal to 10."])


class ChoiceAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_single_choice_and_dropdown(self):
        for type_ in ("single_choice", "dropdown"):
            item = normalized(type_, config={"options": options("A", "B")})
            with self.subTest(type=type_):
                self.assertEqual(self.value(item, "opt_1"), "opt_1")
                for raw in ("B", "opt_9", ["opt_0"], 0):
                    self.assertEqual(self.messages(item, raw), ["Select one of the available options."])

    def test_checkboxes(self):
        item = normalized("checkboxes", config={"options": options("A", "B", "C")})
        self.assertEqual(self.value(item, ["opt_2", "opt_0"]), ["opt_0", "opt_2"])
        self.assertIsNone(self.value(item, []))
        self.assertEqual(self.messages(item, ["opt_0", "opt_0"]), ["Each option can be selected only once."])
        self.assertEqual(self.messages(item, ["opt_9"]), ["Select options from the list."])
        self.assertEqual(self.messages(item, "opt_0"), ["Select options from the list."])
        self.assertEqual(self.messages(item, [0]), ["Select options from the list."])

    def test_checkbox_selection_limits(self):
        config = {"options": options("A", "B", "C", "D"), "min_selections": 2, "max_selections": 3}
        item = normalized("checkboxes", config=config)
        self.assertEqual(self.messages(item, ["opt_0"]), ["Select at least 2 options."])
        self.assertEqual(self.messages(item, ["opt_0", "opt_1", "opt_2", "opt_3"]), ["Select no more than 3 options."])
        one = normalized("checkboxes", config={"options": options("A", "B"), "min_selections": 1, "max_selections": 1})
        self.assertEqual(self.messages(one, ["opt_0", "opt_1"]), ["Select only 1 option."])
        self.assertEqual(self.value(one, ["opt_1"]), ["opt_1"])

    def test_yes_no(self):
        item = normalized("yes_no")
        self.assertIs(self.value(item, True), True)
        self.assertIs(self.value(item, False), False)
        for raw in ("yes", 1, 0):
            with self.subTest(raw=raw):
                self.assertEqual(self.messages(item, raw), ["Choose yes or no."])


class ScaleAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_rating(self):
        item = normalized("rating", config={"max": 4})
        self.assertEqual(self.value(item, 4), 4)
        self.assertEqual(self.value(item, 2.0), 2)
        for raw in (0, 5):
            with self.subTest(raw=raw):
                self.assertEqual(self.messages(item, raw), ["Choose a rating from 1 to 4."])
        for raw in (True, "3", 2.5):
            with self.subTest(raw=raw):
                self.assertEqual(self.messages(item, raw), ["Choose a value from the scale."])

    def test_linear_scale(self):
        item = normalized("linear_scale", config={"min": 0, "max": 3})
        self.assertEqual(self.value(item, 0), 0)
        self.assertEqual(self.messages(item, 4), ["Choose a value from 0 to 3."])
        default = normalized("linear_scale")
        self.assertEqual(self.messages(default, 0), ["Choose a value from 1 to 5."])


class ConsentAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_consent(self):
        item = normalized("consent", config={"statement": "I agree."})
        self.assertIs(self.value(item, True), True)
        self.assertIsNone(self.value(item, False))
        self.assertEqual(self.messages(item, "yes"), ["Tick the box to agree."])
