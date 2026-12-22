"""Which registered ModelAdmins the generic tools reach, and turning a ``"app_label.ModelName"`` into one.

A model is reachable only when I2G Admin registers it (the tools drive its ModelAdmin), the shared safe_orm
denylist allows reading it (the same list the assistant obeys) or it is one of the read-only settings below, and it is
not on the MCP-only list below. Writing additionally needs the safe_orm write rules. Permissions are never decided
here: every tool still asks the ModelAdmin's own ``has_*_permission`` through ``require_permission``.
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
# Settings safe_orm denies by the "config" name rule although they hold no secret (D-6). The generic tools may read
# them, so an Agent can check SMS quiet hours and link rules, the sheet syncs' auto-sync, or the verification limits
# before it acts, but never change them: they choose where outbound syncs write and how sign-in codes are sent.
# Secret-looking fields (the verification HMAC keys) stay hidden like everywhere else.
READ_ONLY_CONFIG_LABELS = frozenset(
    {
        "authn.membersheetsyncconfig",
        "core.sendverificationconfig",
        "mail.smsconfig",
        "projects.pastprojectssheetconfig",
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
    return opts.label_lower in READ_ONLY_CONFIG_LABELS or not is_model_denied(model, write=False)


def is_writable_target(model) -> bool:
    """Whether rows of ``model`` may be written at all, registered or not: as records of its own admin, or as inline
    rows of a parent's change page (D-1). Sign-in contacts, credentials, logs and the read-only settings stay out."""
    label = model._meta.label_lower
    if not is_exposed_target(model) or label in DEDICATED_TOOLS or label in READ_ONLY_CONFIG_LABELS:
        return False
    return not is_model_denied(model, write=True)


def is_exposed(model, *, write: bool = False) -> bool:
    """Whether the generic tools may read (or, with ``write``, change) ``model`` at all."""
    if model not in admin.site._registry or not is_exposed_target(model):
        return False
    if model._meta.label_lower in DEDICATED_TOOLS:
        return False
    return not write or is_writable_target(model)


# Admin actions that deliver email or SMS to real recipients. They stay out of the generic action path unless the
# connection opted in to delivery (full access + allow_delivery) and background jobs are on, so no in-process sender
# starts from a web request. Every action not withheld below is offered, so
# tests/admin_tools/bridge/test_action_review.py fails on an action nobody has reviewed for MCP yet.
# The background job retry is not listed: core.backgroundjob is a dedicated model (DEDICATED_TOOLS), so the generic
# tools never reach it or its actions; retry_background_job replaces them with a kind allowlist and duplicate checks.
DELIVERY_ACTIONS = frozenset(
    {
        ("mail.emailcampaign", "resume_paused_recipients_action"),
        ("mail.smscampaign", "resume_paused_recipients_action"),
    }
)
# Never offered, with the reason describe_model shows and run_admin_action refuses with: the two sheet rewrites and the
# ticket resend run inside the request instead of queueing (a dedicated tool queues each, D-3 for the tickets), and the
# redirects' edge-sync retry pushes to the hosting provider.
NEVER_EXPOSED_ACTIONS = {
    "sync_registrations_to_sheet": "It rewrites the registration sheet in the request; use sync_registration_sheet.",
    "resend_ticket_email": (
        "It sends ticket emails inside the request; use get_ticket_email_status, then send_ticket_emails."
    ),
    "sync_all_members_to_sheet": "It rewrites the member sheet inside the request; use sync_member_sheet.",
    "retry_edge_sync": "It pushes the redirects to the hosting provider; retry it in I2G Admin.",
}
# Actions that always open their own page (they ask for more input) or only download a file. Over MCP they could only
# fail, and only after an Admin approved them, so they are never offered either.
ADMIN_PAGE_ACTIONS = {
    "export_data": (
        "It opens its own page to choose columns and a format, then downloads a file; read rows with search_records."
    ),
    "merge_selected": "It opens its own page to choose the record to keep; merge in I2G Admin.",
    "export_members_to_excel": "It only downloads a file; read members with search_records or find_members.",
    "export_members_to_vcard": "It only downloads a file; read members with search_records or find_members.",
    "export_pages": "It only downloads a file; read pages with cms_get_page.",
}
NO_DELIVERY = (
    "It sends email or SMS. Reconnect with full access and enable campaign sends and registration sheet sync on the "
    "I2G Admin consent page."
)
NO_JOBS = "It sends email or SMS, and background jobs are off on this site; run it in I2G Admin."


def _delivery_refusal(request) -> str:
    """Why this connection may not run a delivery action ("" when it may)."""
    ctx = getattr(request, "mcp_context", None)
    connection = getattr(ctx, "connection", None)
    if not (connection and connection.allow_delivery and connection.allows(FULL)):
        return NO_DELIVERY
    return "" if jobs_enabled() else NO_JOBS


def split_actions(model_admin, request) -> tuple[dict, dict]:
    """``(offered, withheld)``: the admin's actions the generic tools may list and run for this request's
    connection (``{name: action}``), and the others as ``{name: (action, reason)}``."""
    label = model_admin.model._meta.label_lower
    offered, withheld = {}, {}
    for name, action in model_admin.get_actions(request).items():
        reason = NEVER_EXPOSED_ACTIONS.get(name) or ADMIN_PAGE_ACTIONS.get(name)
        if not reason and (label, name) in DELIVERY_ACTIONS:
            reason = _delivery_refusal(request)
        if reason:
            withheld[name] = (action, reason)
        else:
            offered[name] = action
    return offered, withheld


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
