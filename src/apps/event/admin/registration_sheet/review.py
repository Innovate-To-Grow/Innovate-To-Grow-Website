"""The review step of a registration sheet sync: the signed token a review page carries, and its confirmation. Moving
a synced table (``review_move``) is reviewed the same way."""

from django.contrib import messages
from django.core import signing
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.urls import reverse

from apps.event.services import registration_sheet_sync as sync_api

from .form import configuration_fingerprint

REVIEW_SALT = "event.registration-sheet-sync.review"
REVIEW_MAX_AGE = 600
# Messages tagged so are shown in the table editor's card, where the move or reorder was asked for (sheet_sync.html).
EDITOR_MESSAGE = "sheet-editor"


class SheetSyncReviewMixin:
    """The review helpers of ``RegistrationSheetSyncAdminMixin``."""

    @staticmethod
    def _sheet_sync_review(request, event, config, preview, operation, target=None):
        return {
            "operation": operation,
            "token": signing.dumps(
                {
                    "event": str(event.pk),
                    "user": str(request.user.pk),
                    "operation": operation,
                    "config": configuration_fingerprint(event, config),
                    "fingerprint": preview["fingerprint"],
                    "target": target,
                },
                salt=REVIEW_SALT,
            ),
        }

    def _review_table_move(self, request, event, config, page):
        """Review moving the synced table so its header starts at the POSTed row and column; a refused move shows
        why instead of a confirmation, and a move with warnings must have them acknowledged too."""
        try:
            to_row, to_column = int(request.POST.get("move_row", "")), int(request.POST.get("move_column", ""))
        except ValueError as exc:
            raise ValidationError("Choose the cell the table should start at.") from exc
        if not event.registration_sheet_id:
            raise ValidationError("Save a spreadsheet connection before continuing.")
        move = sync_api.review_table_move(event, to_row=to_row, to_column=to_column, config=config)
        if move["blockers"]:
            return self._blocked_review(page, "move", move)
        page.review = {
            **self._sheet_sync_review(
                request, event, config, move, "move", target=[to_row, to_column, bool(move["warnings"])]
            ),
            "move": move,
        }

    @staticmethod
    def _blocked_review(page, operation, change):
        """Show why a move or reorder can't be made in the review card, next to where it was asked for."""
        page.review = {"operation": operation, "move": change, "blocked": True}
        page.status = 400

    def _review_column_order(self, request, event, config, page):
        """Review putting the synced table's columns in the POSTed order (field keys, comma-separated)."""
        order = [key for key in request.POST.get("order", "").split(",") if key]
        if not order:
            raise ValidationError("Drag a column header to choose the new order.")
        if not event.registration_sheet_id:
            raise ValidationError("Save a spreadsheet connection before continuing.")
        reorder = sync_api.review_column_order(event, order=order, config=config)
        if reorder["blockers"]:
            return self._blocked_review(page, "reorder", reorder)
        page.review = {
            **self._sheet_sync_review(
                request, event, config, reorder, "reorder", target=[order, bool(reorder["warnings"])]
            ),
            "move": reorder,
        }

    def _confirm_sheet_sync_review(self, request, event, config, operation):
        if request.POST.get("backup_acknowledged") != "on":
            raise ValidationError("Confirm that a backup will be created before continuing.")
        try:
            review = signing.loads(request.POST.get("review_token", ""), salt=REVIEW_SALT, max_age=REVIEW_MAX_AGE)
        except signing.BadSignature as exc:
            raise ValidationError("This review is missing or expired. Preview the operation again.") from exc
        expected = {
            "event": str(event.pk),
            "user": str(request.user.pk),
            "operation": operation,
            "config": configuration_fingerprint(event, config),
        }
        if any(review.get(key) != value for key, value in expected.items()):
            raise ValidationError("The saved settings or review have changed. Preview the operation again.")
        if operation in {"move", "reorder"} and review["target"][-1]:
            if request.POST.get("warnings_acknowledged") != "on":
                raise ValidationError("Confirm that you accept the warnings before continuing.")
        apply_reviewed_operation(self, request, event, operation, review)
        # A move or reorder was asked for in the table editor: come back to it, not to the top of the page.
        anchor = "#sheet-editor" if operation in {"move", "reorder"} else ""
        return redirect(reverse("admin:event_event_sheet_sync", args=[event.pk]) + anchor)


def apply_reviewed_operation(model_admin, request, event, operation, review):
    """After authenticated confirmation, apply the exact inspected table revision and log the change."""
    if operation == "reorder":
        moved = sync_api.reorder_registration_columns(
            event, order=review["target"][0], expected_fingerprint=review["fingerprint"]
        )
        messages.success(request, f"Backup completed and the columns reordered: {moved}.", extra_tags=EDITOR_MESSAGE)
    elif operation == "move":
        to_row, to_column, _ = review["target"]
        moved_to = sync_api.move_registration_table(
            event, to_row=to_row, to_column=to_column, expected_fingerprint=review["fingerprint"]
        )
        messages.success(
            request,
            f"Backup completed and the table moved to {moved_to}. The header row is now {to_row}.",
            extra_tags=EDITOR_MESSAGE,
        )
    elif operation == "adoption":
        count = sync_api.sync_registrations_to_sheet(
            event, adopt_legacy=True, expected_fingerprint=review["fingerprint"]
        )
        messages.success(request, f"Legacy rows migrated after backup. {count} managed row changes applied.")
    elif operation in {"create", "rebuild"}:
        sync_api.create_registration_worksheet(event, expected_fingerprint=review["fingerprint"])
        messages.success(
            request, "Backup completed and a new managed worksheet created. The previous worksheet was preserved."
        )
    else:
        raise ValidationError("Unknown worksheet operation.")
    model_admin.log_change(
        request, event, f"Completed registration sheet {operation} after preview and backup confirmation."
    )
