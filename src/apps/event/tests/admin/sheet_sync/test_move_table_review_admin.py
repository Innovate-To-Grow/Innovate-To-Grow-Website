"""Moving a synced table from the sheet-sync page: the editor's drop opens a review, and only a confirmed review
with the backup acknowledged moves the table."""

from unittest.mock import patch

from apps.event.services import registration_sheet_sync as sync_api

from .test_registration_sheet_sync_admin import _RegistrationSheetSyncAdminCase

MOVE = {
    "source": "A1:M2",
    "target": "C5:O6",
    "to_row": 5,
    "to_column": 3,
    "blockers": [],
    "warnings": [],
    "fingerprint": "sheet-snapshot-1",
}

REORDER = {
    "order": ["last_name", "order", "first_name"],
    "moved": "A Last Name, C First Name",
    "blockers": [],
    "warnings": [],
    "fingerprint": "sheet-snapshot-1",
}


class MoveTableReviewAdminTest(_RegistrationSheetSyncAdminCase):
    def setUp(self):
        super().setUp()
        self.config()
        for name, value in (
            ("review_table_move", MOVE),
            ("move_registration_table", "C5:O6"),
            ("review_column_order", REORDER),
            ("reorder_registration_columns", "A Last Name, C First Name"),
        ):
            mock = patch.object(sync_api, name, return_value=value)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def review(self, **data):
        return self.client.post(self.url, {"action": "review_move", "move_row": "5", "move_column": "3", **data})

    def test_a_drop_opens_the_move_review(self):
        response = self.review()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Back up and move the table")
        self.assertNotContains(response, "warnings_acknowledged")
        self.assertContains(response, "<strong>A1:M2</strong> to <strong>C5:O6</strong>", html=False)
        self.review_table_move.assert_called_once()
        kwargs = self.review_table_move.call_args.kwargs
        self.assertEqual((kwargs["to_row"], kwargs["to_column"]), (5, 3))
        self.move_registration_table.assert_not_called()

    def test_a_refused_move_shows_why_and_offers_no_confirmation(self):
        self.review_table_move.return_value = {**MOVE, "blockers": ["N1, N2 beside the table's rows hold content."]}
        response = self.review()
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "beside the table&#x27;s rows hold content", status_code=400)
        self.assertNotContains(response, "Back up and move the table", status_code=400)
        self.assertContains(response, "The table can't be moved there", status_code=400)
        self.assertContains(response, f'href="{self.url}#sheet-editor">Back to the table', status_code=400)

    def test_a_drop_without_a_cell_is_refused(self):
        response = self.review(move_row="")
        self.assertContains(response, "Choose the cell the table should start at.", status_code=400)
        self.review_table_move.assert_not_called()

    def test_confirming_moves_the_reviewed_table(self):
        token = self.review().context["review"]["token"]
        response = self.client.post(self.url, {"action": "confirm_move", "review_token": token})
        self.assertEqual(response.status_code, 400)
        self.move_registration_table.assert_not_called()
        response = self.client.post(
            self.url, {"action": "confirm_move", "review_token": token, "backup_acknowledged": "on"}
        )
        self.assertRedirects(response, self.url + "#sheet-editor", fetch_redirect_response=False)
        self.move_registration_table.assert_called_once_with(
            self.event, to_row=5, to_column=3, expected_fingerprint="sheet-snapshot-1"
        )
        page = self.client.get(self.url).content.decode()
        notice = (
            '<div class="sheet-sync-notice sheet-sync-notice--success" role="status">Backup completed and the table'
        )
        self.assertEqual(page.count("Backup completed and the table moved to C5:O6"), 1)
        self.assertLess(page.index('id="sheet-editor"'), page.index(notice))

    def test_a_move_with_warnings_needs_them_accepted(self):
        warning = "N1, N2 beside the table's rows stay where they are."
        self.review_table_move.return_value = {**MOVE, "warnings": [warning]}
        response = self.review()
        self.assertContains(response, "N1, N2 beside the table&#x27;s rows stay where they are.")
        self.assertContains(response, 'name="warnings_acknowledged" required')
        self.assertContains(response, "the sync manages the table again at C5:O6")
        token = response.context["review"]["token"]
        confirm = {"action": "confirm_move", "review_token": token, "backup_acknowledged": "on"}
        response = self.client.post(self.url, confirm)
        self.assertContains(response, "accept the warnings", status_code=400)
        self.move_registration_table.assert_not_called()
        response = self.client.post(self.url, {**confirm, "warnings_acknowledged": "on"})
        self.assertRedirects(response, self.url + "#sheet-editor", fetch_redirect_response=False)
        self.move_registration_table.assert_called_once()

    def test_a_review_for_another_operation_cannot_move_the_table(self):
        token = self.review_token("create")
        response = self.client.post(
            self.url, {"action": "confirm_move", "review_token": token, "backup_acknowledged": "on"}
        )
        self.assertContains(response, "review have changed", status_code=400)
        self.move_registration_table.assert_not_called()

    def test_a_header_drop_opens_the_reorder_review_and_confirming_reorders(self):
        response = self.client.post(self.url, {"action": "review_reorder", "order": "last_name,order,first_name"})
        self.assertContains(response, "Back up and reorder the columns")
        self.assertContains(response, "<strong>A Last Name, C First Name</strong>", html=False)
        self.assertEqual(self.review_column_order.call_args.kwargs["order"], ["last_name", "order", "first_name"])
        token = response.context["review"]["token"]
        response = self.client.post(
            self.url, {"action": "confirm_reorder", "review_token": token, "backup_acknowledged": "on"}
        )
        self.assertRedirects(response, self.url + "#sheet-editor", fetch_redirect_response=False)
        self.reorder_registration_columns.assert_called_once_with(
            self.event, order=["last_name", "order", "first_name"], expected_fingerprint="sheet-snapshot-1"
        )

    def test_a_refused_reorder_shows_why(self):
        self.review_column_order.return_value = {**REORDER, "blockers": ["The columns are already in this order."]}
        response = self.client.post(self.url, {"action": "review_reorder", "order": "order"})
        self.assertContains(response, "already in this order", status_code=400)
        response = self.client.post(self.url, {"action": "review_reorder", "order": ""})
        self.assertContains(response, "Drag a column header", status_code=400)
