"""The live preview end to end: the admin view, the form as the page posts it, and the real sync planning over the
in-memory spreadsheet. It follows the unsaved worksheet field and never writes."""

from unittest.mock import patch

from django import forms
from django.urls import reverse
from rest_framework.test import APIClient

from apps.event.admin.registration_sheet.form import RegistrationSheetSyncForm
from apps.event.tests.helpers import make_superuser
from apps.event.tests.services.registration_sheet.preview.preview_case import PreviewCase


class LivePreviewEngineTest(PreviewCase):
    def setUp(self):
        super().setUp()
        # The worksheet the (unsaved) form names, as the real lookup would open it; the first tab when blank.
        mock = patch(
            "apps.event.services.registration_sheet_sync._get_worksheet",
            side_effect=lambda event, **_options: self.spreadsheet.sheets[event.registration_sheet_gid or 42],
        )
        self.get_worksheet = mock.start()
        self.addCleanup(mock.stop)
        self.sheet.col_count = 30
        self.sheet.values = [["Fall 2026 registrations"]]
        self.empty = self.tab("Empty", cols=30)
        self.client = APIClient()
        self.client.force_login(make_superuser())
        self.url = reverse("admin:event_event_sheet_sync_preview", args=[self.event.pk])

    def page_form(self, **overrides):
        """The settings form as the page posts it: every field at its initial value."""
        form = RegistrationSheetSyncForm(event=self.event, config=self.config)
        data = {}
        for name, field in form.fields.items():
            value = form[name].value()
            if isinstance(field, forms.BooleanField):
                data.update({name: "on"} if value else {})
            elif value is not None:
                data[name] = value
        return {**data, **overrides}

    def test_title_only_tab_warns_where_sync_would_start_and_lists_the_tabs(self):
        response = self.client.post(self.url, self.page_form())
        self.assertContains(response, "Sync would start at AE — 29 blank columns before it.", count=2)
        self.assertContains(response, "1 new registration will be written to “Registrations”, row 2, columns AE–AQ.")
        self.assertContains(response, "“Registrations”: 100 rows × 30 columns now")
        self.assertContains(response, "Tabs in this spreadsheet")
        self.assertContains(response, f'data-use-worksheet="{self.empty.id}"')
        self.assertFalse(self.spreadsheet.batches)
        self.assertEqual([kind for kind, _ in self.spreadsheet.reads], ["metadata", "metadata", "values"])
        self.assertEqual(self.get_worksheet.call_args.kwargs, {"timeout": (5, 20)})

    def test_choosing_the_empty_tab_previews_it_from_column_a(self):
        response = self.client.post(self.url, self.page_form(worksheet_id=str(self.empty.id)))
        self.assertContains(response, "1 new registration will be written to “Empty”, row 2, columns A–M.")
        self.assertContains(response, 'data-preview-state="ok"')
        self.assertNotContains(response, "Sync would start at")
        self.assertContains(response, 'data-use-worksheet="42"')
        self.assertFalse(self.spreadsheet.batches)
        self.event.refresh_from_db()
        self.config.refresh_from_db()
        self.assertIsNone(self.event.registration_sheet_gid)
        self.assertEqual((self.config.header_row, self.config.column_mappings), (1, {}))

    def test_unsaved_column_mapping_moves_the_start_to_column_a(self):
        overrides = {}
        for index, row in enumerate(RegistrationSheetSyncForm(event=self.event, config=self.config).schema):
            if row["key"] in {"order", "registration_id"}:
                overrides[f"field_{index}_column"] = "B" if row["key"] == "order" else "C"
        response = self.client.post(self.url, self.page_form(**overrides, live_tabs="0"))
        self.assertContains(response, "Sync would start at B, not A: column A holds other content, left as it is.")
        self.assertContains(response, "data-tabs-kept")
        self.assertEqual([kind for kind, _ in self.spreadsheet.reads], ["metadata"])
