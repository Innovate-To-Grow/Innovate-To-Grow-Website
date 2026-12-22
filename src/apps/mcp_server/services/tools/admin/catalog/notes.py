"""Notes for models whose rows a sync rewrites, or whose new rows an MCP client cannot finish on its own.

``describe_model`` shows a model's note; ``create_record`` and ``update_record`` repeat it for the row they wrote
when it applies to that row (a project only when it came from the sheet, a new member only when it has no contact).
"""

from django.conf import settings

SCHEDULE_NOTE = (
    "The project schedule sync (sync_project_schedule, or Sync from Google Sheets in I2G Admin) rewrites these rows "
    "from the schedule's Google Sheet: it overwrites their fields and deletes the rows the sheet no longer has, so an "
    "edit made here lasts only until the next sync. Change the sheet instead."
)
PAST_PROJECTS_NOTE = (
    "Projects whose source is 'sheet' come from the past-projects Google Sheet: every sync (sync_past_projects) "
    "overwrites them or deletes them, so change those in the sheet. Rows whose source is 'manual' are never touched "
    "by the sync."
)
MEMBER_NOTE = (
    "A member created here has no email address or phone number (contact emails and phones are read-only over MCP), "
    "so they cannot sign in or receive mail. Add a verified primary email on the member's page in I2G Admin, or "
    "create members there with Members > Import Excel."
)
SCHEDULE_LABELS = frozenset(
    {"event.currentproject", "event.eventschedulesection", "event.eventscheduletrack", "event.eventscheduleslot"}
)


def _member_label() -> str:
    return settings.AUTH_USER_MODEL.lower()


def model_notes(model) -> list[str]:
    """What ``describe_model`` says about ``model`` beyond its admin settings."""
    label = model._meta.label_lower
    if label in SCHEDULE_LABELS:
        return [SCHEDULE_NOTE]
    if label == "projects.project":
        return [PAST_PROJECTS_NOTE]
    if label == _member_label():
        return [MEMBER_NOTE]
    return []


def write_note(obj, *, created: bool) -> str | None:
    """The note a write result carries for ``obj``, the row it just created (or changed)."""
    label = obj._meta.label_lower
    if label in SCHEDULE_LABELS:
        return SCHEDULE_NOTE
    if label == "projects.project":
        return PAST_PROJECTS_NOTE if obj.source == "sheet" else None
    if created and label == _member_label():
        return None if obj.contact_emails.exists() or obj.contact_phones.exists() else MEMBER_NOTE
    return None
