"""Read-only monitoring projections omit raw transport errors, subjects, headers and bodies."""

from django.shortcuts import get_object_or_404
from django.urls import reverse

from apps.mail.admin.email_monitoring import bounce_processing, controls, ses, views

from ...oauth.urls import issuer
from ...tools.core import ToolError
from ..adapters.forms import DELIVERY
from ..framework.dispatch import messages
from ..framework.registry import PK, TEXT, Plan, register_operation
from .addresses import QUERY
from .rates import MAIL

BASE = "mail_email_monitoring"
EMAIL = (
    "id created_at category campaign_id provider recipient status delivery_status last_error_kind "
    "last_http_status attempt_count trace_status total_duration_ms"
).split()
BOUNCE = (
    "id received_at email_id campaign_id category recipient status_code smtp_code classification "
    "is_permanent match_method"
).split()


def fields(obj, columns):
    return {name: getattr(obj, name) for name in columns}


def dashboard(current):
    health = views.health.monitoring_health()
    for key in ("bounces", "trace"):
        for hidden in ("state", "stats", "permission_check"):
            health[key].pop(hidden, None)
    figures = views.overview.overview(current)
    if latest := figures.get("latest_error"):
        figures["latest_error"] = {key: latest.get(key) for key in ("at", "email_id", "http_status", "kind", "code")}
    reasons = views.charts.failure_reasons(current)
    bounces = views.charts.bounce_reasons(current)
    return {
        "range": current.params(),
        "errors": current.errors,
        "figures": figures,
        "charts": views.charts.charts(current),
        "health": health,
        "failure_reasons": [{k: r[k] for k in ("kind", "code", "count", "last_seen")} for r in reasons],
        "bounce_reasons": [{k: v for k, v in r.items() if k != "reason"} for r in bounces],
        "comparisons": views.campaigns.comparisons(current),
        "send_rate": views.overview.send_rate(),
        "probe_count": views.OutboundEmail.objects.filter(
            category=views.EmailCategory.ACCESS_CHECK, created_at__gte=current.start, created_at__lt=current.end
        ).count(),
    }


@register_operation(
    "monitor.report",
    "Read delivery metrics or a page of email or bounce logs. Use Admin query parameters.",
    MAIL,
    permission="view",
    read=True,
    fields={"report": {"enum": ["overview", "emails", "bounces", "ses"]}, "query": QUERY},
    optional=("query",),
    routes=(
        BASE,
        BASE + "_data",
        BASE + "_emails",
        BASE + "_bounces",
        BASE + "_ses",
        BASE + "_ses_data",
        "mail_delivery_dashboard",
        "mail_delivery_dashboard_data",
    ),
)
def report(inv):
    views.require_mail_access(inv.request)
    params = {k: str(v) for k, v in inv.params.get("query", {}).items()}
    section = inv.params["report"]
    if section == "ses":
        data = ses.get_delivery_dashboard_data(days=ses.ses.window_days(params))
        inv.ctx.count_rows(len(data["problem_recipients"]))
        return Plan({"ses": data})
    current = views.scope.parse_scope(params)
    if section == "overview":
        return Plan(dashboard(current))
    log = views.log
    if section == "emails":
        listing = log.email_listing(params)
        rows = log.email_rows(current, listing)
        columns = EMAIL
    else:
        listing = log.bounce_listing(params)
        rows = log.bounce_rows(current, listing)
        columns = BOUNCE
    page = log.paginate(rows, listing)
    inv.ctx.count_rows(len(page))
    return Plan(
        {
            "range": current.params(),
            "filters": listing.filters,
            "pages": page.paginator.num_pages,
            "total": page.paginator.count,
            "rows": [fields(obj, columns) for obj in page],
        }
    )


@register_operation(
    "monitor.campaign",
    "Compare campaign delivery, retries, failures and bounce data.",
    MAIL,
    permission="view",
    read=True,
    fields={"pk": PK},
    routes=(BASE + "_campaign",),
)
def campaign(inv):
    views.require_mail_access(inv.request)
    data = views.campaigns.campaign_monitoring(inv.obj)
    data["failed"] = [fields(row, EMAIL) for row in data["failed"]]
    inv.ctx.count_rows(1 + len(data["failed"]))
    return Plan({"campaign": inv.obj.name, "monitoring": data})


@register_operation(
    "monitor.email",
    "Inspect delivery attempts, trace and bounce history for an outbound message.",
    MAIL,
    permission="view",
    read=True,
    fields={"email_id": PK},
    routes=(BASE + "_email",),
)
def email(inv):
    views.require_mail_access(inv.request)
    obj = get_object_or_404(views.OutboundEmail, pk=inv.params["email_id"])
    data = views.detail.email_detail(obj)
    inv.ctx.count_rows(1 + len(data["attempts"]) + len(data["bounces"]))
    return Plan(
        {
            "email": fields(obj, EMAIL),
            "status": data["status_meaning"],
            "delivery": data["delivery_meaning"],
            "attempts": [
                {
                    "kind": r["kind"],
                    "interrupted": r["interrupted"],
                    **fields(r["attempt"], ("attempt_number", "started_at", "outcome")),
                }
                for r in data["attempts"]
            ],
            "bounces": [fields(row, BOUNCE) for row in data["bounces"]],
            "trace": data["trace"],
            "admin_url": issuer() + reverse("admin:" + BASE + "_email", args=[obj.pk]),
        }
    )


@register_operation(
    "monitor.processing",
    "Manage bounce scans, checkpoints, lookback, Message Trace and permissions.",
    MAIL,
    permission="view",
    opt_ins=DELIVERY,
    fields={
        "action": {"enum": ["scan", "resume", "pause", "rescan", "lookback", "trace", "permissions"]},
        "since": TEXT,
        "lookback_hours": {"type": ["integer", "null"]},
    },
    optional=("since", "lookback_hours"),
    routes=(BASE + "_bounce_processing",),
)
def processing(inv):
    views.require_mail_access(inv.request)
    action = inv.params["action"]
    inv.request.POST.update({k: str(v) for k, v in inv.params.items() if v is not None})
    form = {"rescan": controls.RescanForm, "lookback": controls.LookbackForm}.get(action)
    if form and not (bound := form(inv.request.POST)).is_valid():
        raise ToolError(controls._first_error(bound))
    health = views.health.bounce_processing()
    preview = {"action": action, "mailbox": health["mailbox"], "status": health["level"]}
    inv.ctx.bind_state(preview)

    def commit():
        bounce_processing.apply_control(inv.request)
        return messages(inv.request)

    return Plan(preview, commit)
