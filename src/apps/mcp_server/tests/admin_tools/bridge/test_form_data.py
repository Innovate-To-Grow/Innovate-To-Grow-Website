from datetime import datetime

from django import forms
from django.contrib.admin.widgets import AdminSplitDateTime
from django.test import SimpleTestCase

from apps.mcp_server.services.tools.admin.bridge.form_data import current_data, field_data, to_form_data
from apps.mcp_server.services.tools.core import ToolError


class SplitForm(forms.Form):
    when = forms.SplitDateTimeField(widget=AdminSplitDateTime, required=False)


class FieldDataTests(SimpleTestCase):
    def test_booleans(self):
        self.assertEqual(field_data("a", forms.BooleanField(), True), {"a": "on"})
        self.assertEqual(field_data("a", forms.BooleanField(), False), {})
        self.assertEqual(field_data("a", forms.NullBooleanField(), None), {"a": "unknown"})
        self.assertEqual(field_data("a", forms.NullBooleanField(), False), {"a": "false"})
        with self.assertRaisesMessage(ToolError, "true or false"):
            field_data("a", forms.BooleanField(), "yes")
        with self.assertRaisesMessage(ToolError, "true, false or null"):
            field_data("a", forms.NullBooleanField(), ["yes"])

    def test_json_files_and_multiple_choices(self):
        self.assertEqual(field_data("j", forms.JSONField(), {"a": [1]}), {"j": '{"a": [1]}'})
        self.assertEqual(field_data("j", forms.JSONField(), "[1]"), {"j": "[1]"})
        with self.assertRaisesMessage(ToolError, "upload files in I2G Admin"):
            field_data("f", forms.FileField(), "x")
        multiple = forms.MultipleChoiceField(choices=[("a", "A")])
        self.assertEqual(field_data("m", multiple, ["a", 2]), {"m": ["a", "2"]})
        self.assertEqual(field_data("m", multiple, None), {"m": []})
        with self.assertRaisesMessage(ToolError, "list of values"):
            field_data("m", multiple, "a")
        with self.assertRaisesMessage(ToolError, "list of values"):
            field_data("m", multiple, [["a"]])

    def test_scalars(self):
        self.assertEqual(field_data("c", forms.CharField(), None), {"c": ""})
        self.assertEqual(field_data("c", forms.CharField(), 5), {"c": 5})
        self.assertEqual(field_data("c", forms.CharField(), True), {"c": "True"})
        with self.assertRaisesMessage(ToolError, "single value, not dict"):
            field_data("c", forms.CharField(), {"a": 1})

    def test_split_datetime(self):
        field = SplitForm.base_fields["when"]
        data = field_data("when", field, "2026-05-01T18:30:00")
        self.assertEqual(data, {"when_0": "2026-05-01", "when_1": "18:30:00"})
        self.assertTrue(SplitForm(data).is_valid())
        self.assertEqual(field_data("when", field, "2026-05-01")["when_1"], "00:00:00")
        self.assertEqual(field_data("when", field, None), {"when_0": "", "when_1": ""})
        self.assertEqual(
            field_data("when", field, ["2026-05-01", "10:00"]), {"when_0": "2026-05-01", "when_1": "10:00"}
        )
        with self.assertRaisesMessage(ToolError, "needs 2 parts"):
            field_data("when", field, ["2026-05-01"])
        with self.assertRaisesMessage(ToolError, "ISO 8601 datetime string or a list"):
            field_data("when", field, 5)
        for bad in ("soon", "2026-13-45T99:00:00", "2026-02-30"):
            with self.subTest(bad), self.assertRaisesMessage(ToolError, "must be an ISO 8601 datetime"):
                field_data("when", field, bad)

    def test_to_form_data_merges_fields(self):
        fields = {"a": forms.BooleanField(), "c": forms.CharField()}
        self.assertEqual(to_form_data(fields, {"a": True, "c": "x"}), {"a": "on", "c": "x"})


class CurrentForm(forms.Form):
    name = forms.CharField(initial="kept")
    flag = forms.BooleanField(required=False)
    when = forms.SplitDateTimeField(widget=AdminSplitDateTime, initial=datetime(2026, 5, 1, 18, 30))
    upload = forms.FileField(required=False)
    skipped = forms.CharField(initial="old")


class CurrentDataTests(SimpleTestCase):
    def test_resubmits_shown_values_except_files_and_skipped(self):
        data = current_data(CurrentForm(), skip={"skipped": "new"})
        self.assertEqual(data, {"name": "kept", "when_0": "2026-05-01", "when_1": "18:30:00"})
