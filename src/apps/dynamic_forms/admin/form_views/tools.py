"""The builder page's object tools: lifecycle actions (each opens a confirmation page that POSTs), duplicate, export,
access. Only the tools the user's capabilities and the form's state allow are shown; every page re-checks."""

from django.utils import timezone

from ...constants import LifecycleState
from ..common import capabilities, form_tool_url


def is_scheduling(obj, now=None) -> bool:
    """Publishing now would schedule the form (it opens later)."""
    return bool(obj.opens_at and obj.opens_at > (now or timezone.now()))


def _lifecycle_tools(obj) -> list[tuple[str, str, str]]:
    state = obj.lifecycle_state
    if state == LifecycleState.ARCHIVED:
        return [("unarchive", "Unarchive", "unarchive")]
    tools = [("publish", "Schedule" if is_scheduling(obj) else "Publish", "publish")]
    if state == LifecycleState.PUBLISHED and obj.published_version_id:
        tools.append(("close", "Close", "block"))
    if state == LifecycleState.CLOSED:
        tools.append(("reopen", "Reopen", "lock_open"))
    tools.append(("archive", "Archive", "archive"))
    return tools


def object_tools(request, obj) -> list[dict]:
    caps = capabilities(request, obj)
    tools = _lifecycle_tools(obj) if "publish" in caps else []
    tools += [("duplicate", "Duplicate", "content_copy"), ("export_design", "Export design", "download")]
    if "manage_access" in caps:
        tools.append(("access", "Access", "group"))
    return [
        {"name": name, "title": title, "icon": icon, "url": form_tool_url(obj.pk, name)} for name, title, icon in tools
    ]
