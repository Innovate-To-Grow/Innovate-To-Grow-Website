"""CMS editor helpers and temporary visual previews. Only the signed-in owner gets the preview token."""

from django.conf import settings
from django.core.cache import cache
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.views.decorators.http import require_GET

from apps.cms.admin.analytics.page_view.geo import lookup_ip
from apps.cms.admin.cms.page_admin.editor.responses import store_preview
from apps.cms.models import CMSPage
from apps.cms.serializers.cms import CMSPageSerializer
from apps.cms.services.routing.page_options import app_page_options
from apps.cms.services.routing.route_redirects import normalize_and_validate_cms_page_route, redirect_mapping_conflicts
from apps.cms.services.sanitization.sanitize import sanitize_block_data

from ...oauth.urls import issuer
from ...tools.admin.bridge.lookup import load_object
from ...tools.core import PermissionDeniedError, ToolError
from ...tools.core.admin_request import model_admin_for, require_permission
from ..files.download import authorized_call
from ..framework.registry import PK, TEXT, Plan, register_operation


def require_view(inv):
    if not inv.ma.has_view_permission(inv.request):
        raise PermissionDeniedError("I2G Admin does not allow this lookup.")


@register_operation(
    "cms.embed_options",
    "List embeddable application routes or a CMS page's block picker options.",
    "cms.CMSEmbedWidget",
    permission="view",
    read=True,
    fields={"page_id": PK},
    optional=("page_id",),
    routes=("cms_cmsembedwidget_app_routes", "cms_cmsembedwidget_page_blocks", "cms_cmsembedwidget_page_info"),
)
def embed(inv):
    require_view(inv)
    if "page_id" not in inv.params:
        return Plan({"routes": app_page_options(embed=True)})
    page = load_object(model_admin_for(CMSPage), inv.request, inv.params["page_id"])
    blocks = list(page.blocks.order_by("sort_order").values("sort_order", "block_type", "admin_label"))
    inv.ctx.count_rows(1 + len(blocks))
    return Plan({"title": page.title, "route": page.route, "blocks": blocks})


@register_operation(
    "cms.check_redirect",
    "Validate a proposed redirect and report conflicts.",
    "cms.RouteRedirect",
    permission="view",
    read=True,
    fields={"source_path": TEXT, "destination_path": TEXT, "pk": PK},
    optional=("pk",),
    routes=("cms_routeredirect_conflict_check",),
)
def redirect(inv):
    require_view(inv)
    source, destination, conflicts = redirect_mapping_conflicts(
        inv.params["source_path"], inv.params["destination_path"], exclude_redirect_id=inv.params.get("pk")
    )
    return Plan(
        {
            "source_path": source,
            "destination_path": destination,
            "is_valid": not any(c.code == "invalid" for c in conflicts),
            "has_conflict": bool(conflicts),
            "conflicts": [{"code": c.code, "field": c.field, "message": c.message} for c in conflicts],
        }
    )


@register_operation(
    "analytics.geolocate",
    "Submit this page view's visitor IP to the Admin geolocation service.",
    "cms.PageView",
    permission="view",
    fields={"pk": PK},
    routes=("cms_pageview_ip_geo_lookup",),
)
def geolocate(inv):
    if not inv.obj.ip_address:
        raise ToolError("No IP provided.")

    def commit():
        data, status = lookup_ip(inv.obj.ip_address)
        return {"result": data, "status": status}

    return Plan({"ip": inv.obj.ip_address, "service": "ip-api.com"}, commit)


PAGE = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        **{key: {"type": "string"} for key in ("title", "route", "slug", "page_css_class", "meta_description")},
        "blocks": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["block_type", "data"],
                "properties": {"block_type": TEXT, "data": {"type": "object"}},
            },
        },
    },
}


@register_operation(
    "cms.preview",
    "Render a temporary ten-minute website preview with optional unsaved edits.",
    "cms.CMSPage",
    fields={"pk": PK, "page": PAGE},
    optional=("pk", "page"),
    routes=("cms_cmspage_preview", "mcp_server_preview"),
)
def preview(inv):
    if inv.obj:
        inv.ctx.bind_rows(inv.obj.blocks.all())
    else:
        require_permission(inv.ma, inv.request, "add")
    data = dict(CMSPageSerializer(inv.obj).data) if inv.obj else {}
    data.update(inv.params.get("page", {}))
    route = normalize_and_validate_cms_page_route(data.get("route", ""))
    if not data.get("title") or not route.startswith("/") or route.startswith("//") or "\\" in route:
        raise ToolError("Provide a title and a valid local page route.")
    data["route"] = route
    data["blocks"] = [
        {"block_type": b["block_type"], "data": sanitize_block_data(b["data"]), "sort_order": i}
        for i, b in enumerate(data.get("blocks", []))
    ]

    def commit():
        token = store_preview(data)
        cache.set(f"mcp:cms:{inv.ctx.call.pk}", (route, token, inv.params.get("pk")), timeout=600)
        return {
            "admin_url": issuer() + reverse("admin:mcp_server_preview", args=[inv.ctx.call.pk]),
            "expires_in_seconds": 600,
        }

    return Plan({"title": data["title"], "route": route, "blocks": len(data["blocks"])}, commit)


@require_GET
def preview_link(request, call_id):
    approval = authorized_call(request, call_id)
    cached = cache.get(f"mcp:cms:{call_id}")
    if not cached or approval.arguments.get("operation") != "cms.preview" or not approval.connection.allows("full"):
        raise Http404
    route, token, pk = cached
    ma = model_admin_for(CMSPage)
    if not ma.has_change_permission(request) or (not pk and not ma.has_add_permission(request)):
        raise Http404
    if pk:
        obj = ma.get_object(request, pk)
        if obj is None or not ma.has_change_permission(request, obj):
            raise Http404
    base = (getattr(settings, "FRONTEND_URL", "") or issuer()).rstrip("/")
    response = HttpResponseRedirect(f"{base}{route}?cms_preview_token={token}")
    response["Referrer-Policy"] = "no-referrer"
    response["Cache-Control"] = "private, no-store"
    return response
