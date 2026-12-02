"""Every field run_custom_query allows is a real field of its model, so a query without ``fields`` returns rows.

With no ``fields`` the tool selects every allowlisted name; stale names (ContactPhone.phone_type,
EventRegistration.attendee_title, Ticket.price/capacity, CheckInRecord.timestamp, PageView.created_at) made the query
raise FieldError for those five models.
"""

from django.apps import apps
from django.core.cache import cache
from django.test import TestCase

from apps.system_intelligence.services.query_tools.tool_modules.custom.allowlist import ALLOWED_QUERY_FIELDS, MODEL_MAP
from apps.system_intelligence.services.query_tools.tool_modules.custom.query import run_custom_query


class CustomQueryAllowlistTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_every_allowlisted_name_is_a_concrete_field_of_its_model(self):
        for name, (app_label, model_name) in MODEL_MAP.items():
            model = apps.get_model(app_label, model_name)
            for field_name in sorted(ALLOWED_QUERY_FIELDS[name]):
                with self.subTest(model=name, field=field_name):
                    self.assertTrue(model._meta.get_field(field_name).concrete)

    def test_a_query_without_fields_returns_rows_for_every_model(self):
        for name in MODEL_MAP:
            with self.subTest(model=name):
                header = run_custom_query({"model": name}).split("\n", 1)[0]
                self.assertRegex(header, rf"^Showing \d+ of \d+ result\(s\) from {name}\.$")
