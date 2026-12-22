"""Bounced-address review uses the Admin service's live guards, state fingerprints, and audit."""

from django.shortcuts import get_object_or_404

from apps.mail.admin.email_monitoring import address_actions as actions
from apps.mail.admin.email_monitoring import addresses
from apps.mail.models import BouncedAddress, BouncedAddressAction

from ..files.exports import DOWNLOADS, download_plan
from ..framework.registry import PK, Plan, register_operation
from .rates import MAIL

BASE = "mail_email_monitoring_addresses"
DETAIL = "mail_email_monitoring_address"
QUERY = {"type": "object", "additionalProperties": {"type": ["string", "integer"]}}
COLUMNS = (
    "id",
    "address",
    "status",
    "role",
    "member_id",
    "suggestion",
    "suppression",
    "hard_count",
    "soft_count",
    "last_bounce_at",
    "last_category",
    "last_classification",
    "last_status_code",
    "complaint_count",
    "ses_permanent_count",
)


def row_data(row):
    return {key: getattr(row, key) for key in COLUMNS}


@register_operation(
    "monitor.address",
    "Review a bounced address, linked contacts and available actions.",
    MAIL,
    permission="view",
    read=True,
    fields={"address_id": PK},
    routes=(DETAIL,),
)
def detail(inv):
    actions.require_mail_access(inv.request)
    row = get_object_or_404(BouncedAddress, pk=inv.params["address_id"])
    target = actions.load_target(row)
    history = list(
        BouncedAddressAction.objects.filter(bounced_address=row).values("created_at", "action", "actor_id", "note")[:50]
    )
    inv.ctx.count_rows(1 + len(history) + len(target.member_contacts))
    return Plan(
        {
            "address": row_data(row),
            "history": history,
            "verified_alternatives": [{"pk": str(c.pk), "email": c.email_address} for c in target.other_verified()],
            "actions": {
                k: {"effect": v.effect, "blocked_by": actions.availability(k, inv.request, target).reason}
                for k, v in actions.SPECS.items()
            },
        }
    )


@register_operation(
    "monitor.rebuild",
    "Reclassify stored bounce reports. Counts of purged reports cannot be recovered.",
    MAIL,
    permission="view",
    routes=(BASE + "_rebuild",),
)
def rebuild(inv):
    actions.require_mail_access(inv.request)
    count = BouncedAddress.objects.count()
    inv.ctx.bind_state(count)
    return Plan({"addresses": count}, lambda: {"reclassified": actions.rebuild_counts(inv.request)})


@register_operation(
    "monitor.refresh",
    "Count new reports and refresh the address list's cached contact links.",
    MAIL,
    permission="view",
    fields={"query": QUERY},
    optional=("query",),
    routes=(BASE,),
)
def refresh(inv):
    actions.require_mail_access(inv.request)
    current = addresses.listing.parse_listing(inv.params.get("query", {}))

    def commit():
        counted = addresses._count_new_reports()
        page = addresses.listing.paginate(addresses.listing.rows_for(current), current)
        addresses.refresh_cached_links(list(page.object_list))
        return {"counted": counted}

    return Plan({"filters": current.query()}, commit)


@register_operation(
    "monitor.addresses",
    "Browse or filter bounced addresses with the Admin listing parameters.",
    MAIL,
    permission="view",
    fields={"query": QUERY},
    optional=("query",),
    read=True,
    routes=(BASE,),
)
@register_operation(
    "monitor.export",
    "Export the filtered bounced addresses workbook.",
    MAIL,
    permission="view",
    fields={"query": QUERY},
    optional=("query",),
    routes=(BASE + "_export",),
)
def listing(inv):
    actions.require_mail_access(inv.request)
    current = addresses.listing.parse_listing(inv.params.get("query", {}))
    rows = addresses.listing.rows_for(current)
    if inv.name == "monitor.export":
        inv.ctx.bind_rows(rows)
        return download_plan(inv, {"rows": len(rows)}, lambda: addresses.export_response(rows))
    page = addresses.listing.paginate(rows, current)
    inv.ctx.count_rows(len(page))
    return Plan(
        {
            "rows": [row_data(row) for row in page],
            "total": page.paginator.count,
            "pages": page.paginator.num_pages,
            "status_counts": addresses.listing.status_counts(current.filters),
            "pending": addresses.aggregate.pending(),
        }
    )


DOWNLOADS.add("monitor.export")
