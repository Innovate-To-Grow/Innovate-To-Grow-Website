"""Worksheet helper edge cases: value reading, ID extraction, legacy backups and ID-column protection."""

from types import SimpleNamespace
from unittest.mock import MagicMock

from django.test import SimpleTestCase

from apps.event.services.registration_sheet_sync.worksheet.sheets import (
    RegistrationSyncError,
    backup_legacy_sheet_if_needed,
    ensure_registration_id_protected,
    read_sheet_values,
    registration_ids_from_values,
    service_account_email,
)

ID = "Registration ID"
PROTECTION = "Innovate to Grow application-managed Registration ID"


class ReadValuesTests(SimpleTestCase):
    def test_non_list_values_and_non_list_rows_are_dropped(self):
        self.assertEqual(read_sheet_values(MagicMock(get_all_values=MagicMock(return_value=None))), [])
        worksheet = MagicMock(get_all_values=MagicMock(return_value=[["a"], "junk", ["b"]]))
        self.assertEqual(read_sheet_values(worksheet), [["a"], ["b"]])

    def test_service_account_email(self):
        self.assertEqual(
            service_account_email(MagicMock(get_credentials_info=lambda: {"client_email": "s@example.com"})),
            "s@example.com",
        )
        self.assertEqual(service_account_email(MagicMock(get_credentials_info=lambda: {})), "")
        self.assertEqual(service_account_email(MagicMock(get_credentials_info=lambda: None)), "")


class RegistrationIdsTests(SimpleTestCase):
    def test_empty_sheet_has_no_ids(self):
        self.assertEqual(registration_ids_from_values([]), set())

    def test_ids_are_stripped_and_blank_or_short_rows_skipped(self):
        values = [["Name", ID], ["A", " r1 "], ["B", ""], ["C"], ["D", "r2"]]
        self.assertEqual(registration_ids_from_values(values, expected_header=["Name", ID]), {"r1", "r2"})

    def test_duplicate_or_non_final_id_column_is_rejected(self):
        for header in ([ID, "Name", ID], [ID, "Name"]):
            with self.subTest(header=header), self.assertRaisesMessage(RegistrationSyncError, "no valid final"):
                registration_ids_from_values([header])


class BackupLegacySheetTests(SimpleTestCase):
    def worksheet(self, **attrs):
        spreadsheet = MagicMock()
        return MagicMock(id=7, title="Regs", spreadsheet=spreadsheet, **attrs), spreadsheet

    def test_header_only_or_empty_sheet_needs_no_backup(self):
        worksheet, spreadsheet = self.worksheet()
        backup_legacy_sheet_if_needed(worksheet, [])
        backup_legacy_sheet_if_needed(worksheet, [["Name"]])
        spreadsheet.duplicate_sheet.assert_not_called()

    def test_current_schema_needs_no_backup(self):
        worksheet, spreadsheet = self.worksheet()
        backup_legacy_sheet_if_needed(worksheet, [["Name", ID], ["A", "r1"]], expected_header=["Name", ID])
        backup_legacy_sheet_if_needed(worksheet, [["Name", ID], ["A", "r1"]])
        spreadsheet.duplicate_sheet.assert_not_called()

    def test_legacy_or_drifted_sheet_is_duplicated_first(self):
        for values, expected in (([["Name"], ["A"]], None), ([["Old", ID], ["A", "r"]], ["Name", ID])):
            with self.subTest(values=values):
                worksheet, spreadsheet = self.worksheet()
                backup_legacy_sheet_if_needed(worksheet, values, expected_header=expected)
                kwargs = spreadsheet.duplicate_sheet.call_args.kwargs
                self.assertEqual(kwargs["source_sheet_id"], 7)
                self.assertTrue(kwargs["new_sheet_name"].startswith("Regs backup before Registration ID "))
                self.assertLessEqual(len(kwargs["new_sheet_name"]), 100)

    def test_long_titles_are_cut_to_the_sheet_name_limit(self):
        worksheet, spreadsheet = self.worksheet()
        worksheet.title = "T" * 150
        backup_legacy_sheet_if_needed(worksheet, [["Name"], ["A"]])
        self.assertEqual(len(spreadsheet.duplicate_sheet.call_args.kwargs["new_sheet_name"]), 100)

    def test_refuses_to_replace_a_sheet_it_cannot_back_up(self):
        no_duplicate = SimpleNamespace(id=7, title="Regs", spreadsheet=SimpleNamespace())
        no_id = SimpleNamespace(id=None, title="Regs", spreadsheet=MagicMock())
        for worksheet in (no_duplicate, no_id):
            with self.subTest(worksheet=worksheet), self.assertRaisesMessage(RegistrationSyncError, "backed up"):
                backup_legacy_sheet_if_needed(worksheet, [["Name"], ["A"]])
        no_id.spreadsheet.duplicate_sheet.assert_not_called()


class IdProtectionTests(SimpleTestCase):
    def test_header_must_end_with_registration_id(self):
        for header in ([], [ID, "Name"]):
            with self.subTest(header=header), self.assertRaisesMessage(RegistrationSyncError, "final sheet column"):
                ensure_registration_id_protected(MagicMock(), header)

    def test_worksheet_without_protection_support_is_refused(self):
        for worksheet in (
            SimpleNamespace(id=1, spreadsheet=None, add_protected_range=lambda *a, **k: None),
            SimpleNamespace(id=None, spreadsheet=MagicMock(), add_protected_range=lambda *a, **k: None),
            SimpleNamespace(id=1, spreadsheet=MagicMock(), add_protected_range=None),
        ):
            with (
                self.subTest(worksheet=worksheet),
                self.assertRaisesMessage(RegistrationSyncError, "could not be protected"),
            ):
                ensure_registration_id_protected(worksheet, ["Name", ID])

    def test_stale_own_protections_are_removed_and_foreign_ones_kept(self):
        spreadsheet = MagicMock()
        spreadsheet.fetch_sheet_metadata.return_value = {
            "sheets": [
                {
                    "properties": {"sheetId": 99},
                    "protectedRanges": [{"description": PROTECTION, "protectedRangeId": 1}],
                },
                {
                    "properties": {"sheetId": 42},
                    "protectedRanges": [
                        {"description": "Someone else's lock", "protectedRangeId": 2},
                        {
                            "description": PROTECTION,
                            "protectedRangeId": 3,
                            "range": {"startColumnIndex": 0, "endColumnIndex": 1},
                        },
                        {"description": PROTECTION, "range": {"startColumnIndex": 5, "endColumnIndex": 6}},
                    ],
                },
            ]
        }
        worksheet = MagicMock(id=42, spreadsheet=spreadsheet)

        ensure_registration_id_protected(worksheet, ["Name", "Email", ID])

        worksheet.delete_protected_range.assert_called_once_with(3)
        args, kwargs = worksheet.add_protected_range.call_args
        self.assertEqual(args, ("C:C",))
        self.assertEqual(kwargs["editor_users_emails"], [])

    def test_unreadable_metadata_adds_protection(self):
        spreadsheet = MagicMock(fetch_sheet_metadata=MagicMock(return_value=None))
        worksheet = MagicMock(id=42, spreadsheet=spreadsheet)
        ensure_registration_id_protected(worksheet, [ID])
        worksheet.delete_protected_range.assert_not_called()
        self.assertEqual(worksheet.add_protected_range.call_args.args, ("A:A",))

    def test_private_spreadsheet_attribute_is_used_as_fallback(self):
        spreadsheet = MagicMock()
        spreadsheet.fetch_sheet_metadata.return_value = {"sheets": []}
        worksheet = MagicMock(id=42, spreadsheet=None, _spreadsheet=spreadsheet)
        ensure_registration_id_protected(worksheet, ["Name", ID])
        spreadsheet.fetch_sheet_metadata.assert_called_once()
        worksheet.add_protected_range.assert_called_once()
