"""Which registered ModelAdmins the generic tools reach, and turning a ``"app_label.ModelName"`` into one.

A model is reachable only when I2G Admin registers it (the tools drive its ModelAdmin), the shared safe_orm
denylist allows reading it (the same list the assistant obeys), and it is not on the MCP-only list below.
Writing additionally needs the safe_orm write rules. Permissions are never decided here: every tool still asks the
ModelAdmin's own ``has_*_permission`` through ``require_permission``.
"""

from django.contrib import admin

from apps.core.services.db_tools.safe_orm import is_model_denied

from ...core import ToolError

# Whole apps an AI client never reaches through the generic tools: the MCP server's own grants and audit trail,
# Django's admin log, groups/permissions, content types, sessions and JWT blacklists.
MCP_DENIED_APP_LABELS = frozenset({"mcp_server", "admin", "auth", "contenttypes", "sessions", "token_blacklist"})
# Single models that are sign-in credentials in all but name (an impersonation or login link signs in as a member).
MCP_DENIED_MODEL_LABELS = frozenset({"authn.impersonationtoken", "mail.loginlinktoken"})
# Models the generic tools leave out because hand-written tools own them (and keep their invariants).
DEDICATED_TOOLS = {"cms.cmspage": "the cms_* tools", "cms.cmsblock": "the cms_* tools"}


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
    return not (write and is_model_denied(model, write=True))


def exposed_actions(model_admin, request):
    """Keep synchronous registration exports out of the generic action path, including older grants."""
    return {
        name: action
        for name, action in model_admin.get_actions(request).items()
        if name != "sync_registrations_to_sheet"
    }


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
