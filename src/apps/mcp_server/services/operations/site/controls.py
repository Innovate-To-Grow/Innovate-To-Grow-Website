"""Site-wide policies, sync intervals and usage reports."""

from apps.core.admin.common.controls import save_sync_settings
from apps.core.admin.request_limits import views as limits
from apps.core.models import RequestRateLimitPolicy
from apps.system_intelligence.admin.usage.dashboard import get_dashboard_context

from ...tools.admin.bridge.form_data import current_data, form_errors, to_form_data
from ...tools.admin.bridge.lookup import load_object
from ...tools.core import ToolError
from ..adapters.forms import SHEET
from ..framework.registry import FLAG, TEXT, VALUES, Plan, register_operation

SITE = "core.SiteMaintenanceControl"
AI = "system_intelligence.SystemIntelligenceConfig"


@register_operation(
    "site.limits",
    "Inspect request limits and their effective status.",
    SITE,
    permission="view",
    read=True,
    routes=("core_request_limits", "core_request_limits_status"),
)
def status(inv):
    rows = limits.policies()
    result = limits.status_payload(limits.overview(rows), {k: o.label for k, o in rows.items()})
    inv.ctx.count_rows(len(rows))
    return Plan(
        {"status": result, "policies": {k: limits.RequestLimitPolicyForm(instance=o).before for k, o in rows.items()}}
    )


@register_operation(
    "site.set_limit",
    "Change a request rate policy using its Admin form.",
    SITE,
    permission="view",
    fields={"scope": TEXT, "values": VALUES},
    routes=("core_request_limits",),
)
def edit(inv):
    key = inv.params["scope"]
    values = inv.params["values"]
    RequestRateLimitPolicy.objects.select_for_update().filter(scope=key).exists()
    obj = limits.policies().get(key)
    if not obj:
        raise ToolError("Unknown request limit scope.")
    blank = limits.RequestLimitPolicyForm(instance=obj)
    if set(values) - set(blank.fields):
        raise ToolError("Unknown field. Use site.limits for policy values.")
    inv.ctx.bind_state(blank.before)
    data = current_data(blank, skip=values) | to_form_data(blank.fields, values)
    form = limits.RequestLimitPolicyForm(data, instance=obj)
    if not form.is_valid():
        raise ToolError(str(form_errors(form)))
    return Plan({"changes": form.change_summary()}, lambda: {"changed": limits._save(inv.request, {key: form})})


@register_operation(
    "intelligence.usage",
    "Read the site AI usage dashboard.",
    AI,
    permission="view",
    read=True,
    fields={"force": FLAG},
    optional=("force",),
    routes=("system_intelligence_usage_dashboard", "system_intelligence_usage_data"),
)
def usage(inv):
    return Plan({"dashboard": get_dashboard_context(force=inv.params.get("force", False))})


def sync_settings(inv):
    schedule = inv.name == "schedule.auto_sync"
    config = inv.ma._overview_schedule() if schedule else inv.ma.model.load()
    if config is None:
        raise ToolError("No active configuration to update.")
    obj = load_object(inv.ma, inv.request, config.pk, permission="change")
    inv.ctx.bind_rows([obj])
    maximum = 1440 if schedule else 10080
    enabled = inv.params["auto_sync_enabled"]
    minutes = inv.params["sync_interval_minutes"]

    def commit():
        save_sync_settings(obj, enabled, minutes, maximum)
        return {"pk": str(obj.pk), "interval": obj.sync_interval_minutes, "enabled": obj.auto_sync_enabled}

    preview = {"pk": str(obj.pk), "enabled": enabled, "interval": max(1, min(minutes, maximum))}
    if not schedule:
        preview.update(sheet_id=obj.sheet_id, worksheet_name=obj.worksheet_name)
    return Plan(preview, commit)


for key, model, route in (
    ("schedule", "event.CurrentProjectSchedule", "event_currentprojectschedule_save_sync_settings"),
    ("past_projects", "projects.PastProjectsSheetConfig", "projects_pastprojectssheetconfig_save_sync_settings"),
):
    register_operation(
        f"{key}.auto_sync",
        "Save the overview's Google Sheets sync interval.",
        model,
        fields={"auto_sync_enabled": FLAG, "sync_interval_minutes": {"type": "integer"}},
        opt_ins=SHEET,
        routes=(route,),
    )(sync_settings)
