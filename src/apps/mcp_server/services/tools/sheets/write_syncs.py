"""D-8: a record write that starts an outbound sync through the apps' own signals says so.

Saving an event, a registration, a ticket type or a question marks the event's registration Google Sheet out of date
(``event.signals``) and, with automatic sync on, the worker rewrites the sheet. Saving a member, an email or a phone
queues the member Google Sheet sync when it is on (``authn.signals``). Saving a redirect that is or was live, or one
the hosting already manages, pushes the redirect rules to AWS Amplify (``cms.signals``). ``delete_record`` starts the
same sheet syncs for the rows it removes, cascades included, but no redirect push. Those syncs stay: suppressing
them would leave the sheets stale, and gating them would break ordinary edits at *Read and edit*. So each sync a write
starts is noted on the call (``ctx.note_side_effect``: the call log keeps it and the call counts as partly
reversible) and added to the write result's messages. The checks mirror each signal's own tests (a connected sheet,
the member sync on with auto-sync, Amplify configured with background jobs on); a registration sheet set to manual
sync is still named, since the change waits there for the next sync.
"""

from django.contrib import messages

from apps.authn.models import MemberSheetSyncConfig
from apps.cms.services.amplify.jobs import get_amplify_redirect_sync_status
from apps.event.models import Event

REGISTRATION_SHEET = (
    "This event has a connected registration Google Sheet: the change marks the sheet out of date, and with automatic "
    "sync on the background worker rewrites it. A rollback does not undo a sheet update."
)
MEMBER_SHEET = (
    "The member Google Sheet sync is on: saving a member, an email or a phone queues a rewrite of the member sheet. A "
    "rollback does not undo a sheet update."
)
AMPLIFY = (
    "Saving a redirect that is or was live pushes the site's redirect rules to the hosting (AWS Amplify) once the "
    "change is saved; a rollback pushes them again."
)
# Rows whose save or delete reschedules their event's registration sheet, and where each keeps the event's pk.
EVENT_ROWS = {
    "event.event": "pk",
    "event.eventregistration": "event_id",
    "event.ticket": "event_id",
    "event.question": "event_id",
}
MEMBER_ROWS = frozenset({"authn.member", "authn.contactemail", "authn.contactphone"})
REDIRECT = "cms.routeredirect"


def note_write_syncs(ctx, request, rows, *, was_live: bool = False, deleted: bool = False) -> list[str]:
    """Note every outbound sync that saving ``rows`` (the record and its inline children) started; ``was_live``:
    the redirect being changed was active before the write. ``deleted``: ``rows`` are what a ``delete_record``
    removed, cascades included (an event's own rows start nothing once the event is gone, and deleting a redirect
    pushes nothing). Returns the notes."""
    labels = {row._meta.label_lower for row in rows}
    notes = []
    if _registration_sheet_connected(rows):
        notes.append(REGISTRATION_SHEET)
    if labels & MEMBER_ROWS and _member_sheet_on():
        notes.append(MEMBER_SHEET)
    if REDIRECT in labels and not deleted and _redirect_pushed(rows, was_live):
        notes.append(AMPLIFY)
    for note in notes:
        ctx.note_side_effect(note)
        messages.info(request, note)
    return notes


def _registration_sheet_connected(rows) -> bool:
    event_ids = {getattr(row, EVENT_ROWS[row._meta.label_lower]) for row in rows if row._meta.label_lower in EVENT_ROWS}
    event_ids.discard(None)
    return bool(event_ids) and Event.objects.filter(pk__in=event_ids).exclude(registration_sheet_id="").exists()


def _member_sheet_on() -> bool:
    config = MemberSheetSyncConfig.load()
    return config.is_configured and config.auto_sync_enabled


def _redirect_pushed(rows, was_live: bool) -> bool:
    redirects = [row for row in rows if row._meta.label_lower == REDIRECT]
    if not (was_live or any(row.is_active or row.edge_rule_managed for row in redirects)):
        return False
    status = get_amplify_redirect_sync_status()
    return status["configured"] and status["jobs_enabled"]
