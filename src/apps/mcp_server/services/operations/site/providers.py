"""Provider probes use configured identities. Never return credentials or raw upstream errors."""

from django.apps import apps

from apps.core.admin.common.controls import activate_config
from apps.core.admin.service_credentials.gmail_api import views as gmail
from apps.core.admin.service_credentials.microsoft_graph import access_check as graph
from apps.core.admin.service_credentials.microsoft_graph import permissions as graph_permissions
from apps.system_intelligence.admin.config import provider_keys

from ...tools.admin.related.selection import deletion
from ...tools.core import ToolError
from ...tools.core.admin_request import collected_messages
from ..adapters.forms import DELIVERY, SHEET
from ..framework.registry import FLAG, PK, TEXT, Plan, register_operation
from .controls import AI

AWS = "core.AWSCredentialConfig"
GRAPH = "core.MicrosoftGraphProviderConfig"
LLM = "system_intelligence.LLMProviderConfig"


def activate(inv):
    current = inv.ma.model.objects.select_for_update().filter(is_active=True)
    inv.ctx.bind_rows(current)

    def commit():
        fields = ["is_active", "updated_at"] if inv.ma.model._meta.label == AI else None
        activate_config(inv.obj, update_fields=fields)
        return {"active": str(inv.obj.pk)}

    return Plan({"activate": inv.obj.name, "replaces": [obj.name for obj in current]}, commit)


for model, opts in (
    (AWS, DELIVERY),
    ("core.GmailAccessAccount", DELIVERY),
    ("core.GoogleCredentialConfig", SHEET),
    (AI, ()),
):
    register_operation(
        f"{model}.activate",
        "Activate this configuration and deactivate its predecessor.",
        model,
        fields={"pk": PK},
        opt_ins=opts,
        routes=(model.lower().replace(".", "_") + "_activate_this_config",),
    )(activate)


def remove(inv):
    rows, counts = deletion(inv.ma, inv.request, [inv.obj])
    inv.ctx.bind_rows(rows)

    def commit():
        inv.ma.log_deletions(inv.request, [inv.obj])
        inv.ma.delete_model(inv.request, inv.obj)
        return {"deleted": inv.params["pk"]}

    return Plan({"pk": inv.params["pk"], "cascades": counts}, commit)


register_operation(
    "intelligence.delete", "Delete an inactive assistant configuration.", AI, permission="delete", fields={"pk": PK}
)(remove)


def outcome(request):
    # The UI includes the model reply and sometimes exception text. Only report the outcome here.
    return {"status": [m["level"] for m in collected_messages(request)]}


@register_operation(
    "providers.bedrock",
    "Send one billable Bedrock Converse request with the selected credentials.",
    AWS,
    fields={"pk": PK},
    routes=("core_awscredentialconfig_test_bedrock_api",),
)
def bedrock(inv):
    config = apps.get_model(AI).load()
    inv.ctx.bind_rows([config] if config.pk else [])

    def commit():
        inv.ma.run_bedrock_probe(inv.request, inv.obj)
        return outcome(inv.request)

    return Plan({"model": config.model_id, "configuration": inv.obj.name}, commit)


@register_operation(
    "providers.test_ai",
    "Send a billable connectivity probe to this configured AI provider.",
    LLM,
    fields={"pk": PK, "model_id": TEXT},
    routes=("system_intelligence_llmproviderconfig_test_connection_action",),
)
def probe(inv):
    obj = inv.obj
    if obj.is_bedrock or not obj.key_configured:
        raise ToolError("Choose a provider with an installed key. For Bedrock use providers.bedrock.")
    form = provider_keys.TestConnectionForm(inv.params, suggestions=provider_keys.suggested_models(obj.preset))
    if not form.is_valid():
        raise ToolError("Invalid model ID.")
    model = form.cleaned_data["model_id"].strip()

    def commit():
        inv.ma._run_probe(inv.request, obj, model)
        return outcome(inv.request)

    return Plan({"provider": obj.name, "model": model}, commit)


@register_operation(
    "providers.graph_permissions",
    "Check Graph grants and Message Trace, and record the evidence.",
    GRAPH,
    fields={"pk": PK},
    routes=("core_microsoftgraphproviderconfig_check_permissions",),
)
def permissions(inv):
    if wait := graph_permissions.cooldown_seconds(inv.obj):
        raise ToolError(graph_permissions.COOLING_DOWN.format(seconds=wait))
    inv.ctx.bind_rows(inv.obj.certificates.all())

    def commit():
        report, check = graph_permissions.permissions.run_and_record(inv.obj, checked_by=inv.request.user)
        return {"check": str(check.pk), "token_ok": report.token_ok, "summary": report.summary()}

    return Plan({"provider": inv.obj.name}, commit)


@register_operation(
    "providers.graph_access",
    "Run and record the Graph access check, including real probe emails.",
    GRAPH,
    fields={"pk": PK},
    opt_ins=DELIVERY,
    routes=("core_microsoftgraphproviderconfig_run_access_check",),
)
def graph_access(inv):
    obj = inv.obj
    mailbox = obj.access_check_deny_mailbox
    if problem := graph.precondition_problem(obj, mailbox):
        raise ToolError(problem)
    inv.ctx.bind_rows([*obj.mailbox_scopes.all(), *obj.certificates.all()])

    def commit():
        report, check = graph.run_and_record(
            obj, deny_mailbox=mailbox, source=graph.MicrosoftGraphAccessCheck.Source.ADMIN, run_by=inv.request.user
        )
        return {"check": str(check.pk), "verdict": check.verdict, "summary": report.summary()}

    return Plan({"provider": obj.name, "deny_mailbox": mailbox}, commit)


@register_operation(
    "providers.gmail_access",
    "Check Gmail API delegation, optionally sending real probe emails.",
    "core.GmailApiProviderConfig",
    fields={"pk": PK, "send": FLAG, "breadth": FLAG},
    opt_ins=DELIVERY,
    routes=("core_gmailapiproviderconfig_run_access_check",),
)
def gmail_access(inv):
    if problem := gmail.precondition_problem(inv.obj):
        raise ToolError(problem)
    form = gmail.AccessCheckForm(inv.params)
    if not form.is_valid():
        raise ToolError("Invalid Gmail access check options.")
    subjects = inv.obj.subjects.all()
    inv.ctx.bind_rows(subjects)

    def commit():
        report = gmail.run_access_check(inv.obj, **form.cleaned_data)
        return {"failed": report.failed, "recorded": report.recorded, "summary": report.summary()}

    return Plan({"accounts": len(subjects), **form.cleaned_data}, commit)
