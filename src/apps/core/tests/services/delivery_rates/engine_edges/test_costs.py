"""``Costs`` refuses impossible request costs before anything is admitted."""

from django.test import SimpleTestCase

from apps.core.services.delivery_rates import Costs


class CostsValidationTests(SimpleTestCase):
    def test_impossible_costs_are_refused(self):
        for label, values in (
            ("zero pace", {"pace": 0}),
            ("negative budget", {"budget": -1}),
            ("negative messages", {"messages": -1}),
            ("more external than budget", {"budget": 1, "external": 2}),
            ("an SMS of no parts", {"parts": 0}),
        ):
            with self.subTest(label), self.assertRaises(ValueError):
                Costs(**values)

    def test_the_internal_share_and_whether_anything_is_counted(self):
        costs = Costs(budget=5, external=2, messages=1, parts=1)
        self.assertEqual((costs.internal, costs.counted), (3, True))
        self.assertFalse(Costs().counted)
