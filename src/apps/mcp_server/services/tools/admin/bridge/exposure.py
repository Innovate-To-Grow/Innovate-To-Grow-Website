"""Which registered ModelAdmins the generic tools reach, and turning a ``"app_label.ModelName"`` into one.

A model is reachable only when I2G Admin registers it (the tools drive its ModelAdmin), the shared safe_orm
denylist allows reading it (the same list the assistant obeys), and it is not on the MCP-only list below.
Writing additionally needs the safe_orm write rules. Permissions are never decided here: every tool still asks the
ModelAdmin's own ``has_*_permission`` through ``require_permission``.
"""

from django.contrib import admin

from apps.core.services.background_jobs import jobs_enabled
from apps.core.services.db_tools.safe_orm import is_model_denied

from ...core import FULL, ToolError

# Whole apps an AI client never reaches through the generic tools: the MCP server's own grants and audit trail,
# Django's admin log, groups/permissions, content types, sessions and JWT blacklists.
MCP_DENIED_APP_LABELS = frozenset({"mcp_server", "admin", "auth", "contenttypes", "sessions", "token_blacklist"})
# Single models that are sign-in credentials in all but name (an impersonation or login link signs in as a member),
# and the AI assistant's conversation logs (D-7): visitors' and staff's own chats with the site assistant, read only by
# Admins in I2G Admin -> AI usage, never handed to another AI client.
MCP_DENIED_MODEL_LABELS = frozenset(
    {
        "authn.impersonationtoken",
        "mail.loginlinktoken",
        "system_intelligence.assistantconversationlog",
        "system_intelligence.assistantmessagelog",
    }
)
# Models the generic tools leave out because hand-written tools own them (and keep their invariants).
DEDICATED_TOOLS = {
    "cms.cmspage": "the cms_* tools",
    "cms.cmsblock": "the cms_* tools",
    # A job row holds its raw payload (addresses, message ids); its retry has a kind allowlist and duplicate checks.
    "core.backgroundjob": "get_background_job_status and retry_background_job",
}
# Fields that choose where a dedicated sync tool reads from: an MCP client never re-points them at another sheet.
SOURCE_FIELDS = {"event.currentprojectschedule": frozenset({"sheet_id", "tracks_gid", "projects_gid"})}


def is_source_field(model, name: str) -> bool:
    return name in SOURCE_FIELDS.get(model._meta.label_lower, ())


def is_exposed_target(model) -> bool:
    """Whether rows of ``model`` may be shown at all (as related pks or inline children), registered or not."""
    opts = model._meta
    if opts.app_label in MCP_DENIED_APP_LABELS or opts.label_lower in MCP_DENIED_MODEL_LABELS:
        return False
    return not is_model_denied(model, write=False)


def is_exposed(model, *, write: bool = False) -> bool:
    """Whether the generic tools may read (or, with ``write``, change) ``model`` at all."""
    if model not in admin.site._registry or not is_exposed_target(model):
        return False
    if model._meta.label_lower in DEDICATED_TOOLS:
        return False
    return not (write and is_model_denied(model, write=True))


# Admin actions that deliver email or SMS to real recipients. They stay out of the generic action path unless the
# connection opted in to delivery (full access + allow_delivery) and background jobs are on, so no in-process sender
# starts from a web request. Never offered: the registration sheet export (sync_registration_sheet replaces it), the
# ticket email resend and the full member sheet rewrite, which both run inside the request instead of queueing, and
# the redirects' Amplify edge-sync retry, which pushes to the hosting provider. Every other action is offered, so
# tests/admin_tools/bridge/test_action_review.py fails on an action nobody has reviewed for MCP yet.
# The background job retry is not listed: core.backgroundjob is a dedicated model (DEDICATED_TOOLS), so the generic
# tools never reach it or its actions; retry_background_job replaces them with a kind allowlist and duplicate checks.
DELIVERY_ACTIONS = frozenset(
    {
        ("mail.emailcampaign", "resume_paused_recipients_action"),
        ("mail.smscampaign", "resume_paused_recipients_action"),
    }
)
NEVER_EXPOSED_ACTIONS = frozenset(
    {"sync_registrations_to_sheet", "resend_ticket_email", "sync_all_members_to_sheet", "retry_edge_sync"}
)


def _delivery_allowed(request) -> bool:
    ctx = getattr(request, "mcp_context", None)
    connection = getattr(ctx, "connection", None)
    return bool(connection and connection.allow_delivery and connection.allows(FULL) and jobs_enabled())


def exposed_actions(model_admin, request):
    """The admin's actions the generic tools may list and run for this request's connection."""
    label = model_admin.model._meta.label_lower
    delivery_allowed = None
    exposed = {}
    for name, action in model_admin.get_actions(request).items():
        if name in NEVER_EXPOSED_ACTIONS:
            continue
        if (label, name) in DELIVERY_ACTIONS:
            if delivery_allowed is None:
                delivery_allowed = _delivery_allowed(request)
            if not delivery_allowed:
                continue
        exposed[name] = action
    return exposed


def exposed_admins():
    """``(model, model_admin)`` for every readable registered model, ordered by label."""
    pairs = [(model, model_admin) for model, model_admin in admin.site._registry.items() if is_exposed(model)]
    return sorted(pairs, key=lambda pair: pair[0]._meta.label_lower)


def resolve_model(label, *, write: bool = False):
    """The model and ModelAdmin named by ``label`` (``"projects.Semester"``, any case), or a ToolError the AI can
    act on (unknown label, or a model it may not read / change)."""
    if not isinstance(label, str) or "." not in label:
        raise ToolError('Give the model as "app_label.ModelName", e.g. "projects.Semester" (see list_models).')
    wanted = label.strip().lower()
    for model, model_admin in admin.site._registry.items():
        if model._meta.label_lower != wanted:
            continue
        if not is_exposed(model):
            dedicated = DEDICATED_TOOLS.get(wanted)
            hint = f" Use {dedicated} instead." if dedicated else ""
            raise ToolError(f"{model._meta.label} is not available through the generic tools.{hint}")
        if write and not is_exposed(model, write=True):
            raise ToolError(f"{model._meta.label} is read-only over MCP; change it in I2G Admin.")
        return model, model_admin
    raise ToolError(f"Unknown model '{label}'. Use list_models to see the models you can reach.")
