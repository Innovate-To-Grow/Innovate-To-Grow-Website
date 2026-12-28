"""Content workflows use the same importers, scanners and actions as their Admin pages."""

from apps.cms.admin.cms.page_admin.import_export import process_page_data
from apps.cms.models import CMSBlock
from apps.cms.services.pages.sponsors.merge import custom_walls_for_merge, merge_sponsors
from apps.cms.services.pages.sponsors.wall_locks import SponsorWallConflict
from apps.projects.admin.semester import import_catalog
from apps.projects.models import Project

from ...tools.admin.related.selection import selected_rows
from ...tools.admin.related.uploads import upload
from ...tools.core import ToolError
from ...tools.core.admin_request import model_admin_for, require_permission
from ..framework.dispatch import messages
from ..framework.registry import FILE, FLAG, PK, PKS, VALUES, Plan, register_operation


@register_operation(
    "projects.publish_all", "Publish all unpublished semesters.", "projects.Semester", routes=("projects_publish_all",)
)
def publish_all(inv):
    qs = inv.ma.get_queryset(inv.request).filter(is_published=False)
    for obj in qs:
        require_permission(inv.ma, inv.request, "change", obj)
    inv.ctx.bind_rows(qs)
    ids = [obj.pk for obj in qs]
    inv.ctx.bind_rows(Project.objects.filter(semester_id__in=ids))

    def commit():
        inv.ma.publish_selected(inv.request, qs.filter(pk__in=ids))
        return messages(inv.request)

    return Plan({"publish": [obj.label for obj in qs]}, commit)


@register_operation(
    "projects.import",
    "Import UTF-8 CSV projects and optionally publish their semesters.",
    "projects.Semester",
    fields={"csv": FILE, "publish": FLAG},
    routes=("projects_import_csv",),
)
def projects(inv):
    require_permission(model_admin_for(Project), inv.request, "add")
    require_permission(inv.ma, inv.request, "add")
    publish = inv.params["publish"]

    def run(dry_run):
        result = import_catalog(upload(inv.params["csv"]), dry_run=dry_run, publish=publish)
        return {"created": result.created, "skipped": result.skipped, "errors": result.errors[:20], "publish": publish}

    preview = run(True)
    inv.ctx.bind_rows(inv.ma.get_queryset(inv.request), result=preview)
    return Plan(preview, lambda: run(False))


@register_operation(
    "cms.import",
    "Import CMS pages by slug. Existing block lists are replaced.",
    "cms.CMSPage",
    fields={"pages": {"type": "array", "items": VALUES, "minItems": 1, "maxItems": 100}},
    routes=("cms_cmspage_import",),
)
def pages(inv):
    pages_data = inv.params["pages"]
    slugs = [item.get("slug") for item in pages_data]
    if not all(isinstance(slug, str) and slug for slug in slugs) or len(set(slugs)) != len(slugs):
        raise ToolError("Provide a distinct slug for each page.")
    existing = list(inv.ma.model.objects.select_for_update().filter(slug__in=slugs))
    visible = inv.ma.get_queryset(inv.request).filter(slug__in=slugs)
    if len(existing) != visible.count():
        raise ToolError("One or more of these pages is unavailable.")
    for page in existing:
        require_permission(inv.ma, inv.request, "change", page)
    if len(existing) < len(slugs):
        require_permission(inv.ma, inv.request, "add")

    def run(action):
        results = process_page_data(pages_data, action=action, default_status="draft", validate_required=True)
        return {"results": results}

    result = run("dry_run")
    inv.ctx.bind_rows([*existing, *CMSBlock.objects.filter(page__in=existing)], result=result)
    return Plan(result, lambda: run("execute"))


@register_operation(
    "sponsor.merge",
    "Merge sponsors into the selected target and update custom walls.",
    "cms.Sponsor",
    fields={"pks": PKS, "target": PK},
    actions=("merge_selected",),
)
def merge(inv):
    pks, qs = selected_rows(inv.ma, inv.request, inv.params["pks"])
    target = next((s for s in qs if str(s.pk) == inv.params["target"]), None)
    if "merge_selected" not in inv.ma.get_actions(inv.request) or not target or len(pks) < 2:
        raise ToolError("Select at least two sponsors and choose one of them as target.")
    # bind_rows locks blocks during replay. Acquire the parent page locks first, in editor order.
    try:
        walls = custom_walls_for_merge(set(pks) - {str(target.pk)}, lock=inv.ctx.approved)
    except SponsorWallConflict as exc:
        raise ToolError(
            f"{exc.messages[0]} Nothing was merged. Request a fresh preview and approval in I2G Admin."
        ) from exc
    inv.ctx.bind_rows(
        [
            *qs,
            *(year for s in qs for year in s.years.all()),
            *(a for s in qs for a in s.aliases.all()),
            *walls,
        ]
    )
    return Plan(
        {"keep": target.name, "sponsors": [s.name for s in qs]},
        lambda: {"merged": merge_sponsors(target, qs, locked_walls=walls)},
    )
