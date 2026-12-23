"""The form builder and lifecycle. Object permissions come from the same per-form grants as the browser."""

from functools import partial

from apps.dynamic_forms.admin.common import require
from apps.dynamic_forms.admin.form_views import copies, delete, endpoints, lifecycle

from ...tools.admin.related.uploads import upload
from ...tools.core import ToolError
from ...tools.core.admin_request import require_permission
from ..framework.registry import FILE, PK, TEXT, Plan, register_operation

FORM = "dynamic_forms.DynamicForm"
PREFIX = "dynamic_forms_dynamicform_"


def grant(capability, ma, request, obj):
    require(request, obj, capability)


def may_delete(ma, request, obj):
    require(request, obj, "manage_access")
    require_permission(ma, request, "delete", obj)


@register_operation(
    "forms.design",
    "Read a form design and preview the draft.",
    FORM,
    permission="view",
    read=True,
    fields={"pk": PK},
    routes=(PREFIX + "preview_definition", PREFIX + "export_design"),
)
def design(inv):
    inv.ctx.count_rows(1)
    data = {
        "design": copies.export_form(inv.obj),
        "preview": endpoints.draft_definition(inv.obj),
        "draft_revision": inv.obj.draft_revision,
    }
    return Plan(data)


@register_operation(
    "forms.picker",
    "List forms available to the CMS picker.",
    FORM,
    permission="view",
    read=True,
    routes=(PREFIX + "picker_options",),
)
def picker(inv):
    items = endpoints.picker_options(inv.request)
    inv.ctx.count_rows(len(items))
    return Plan({"forms": items})


@register_operation(
    "forms.duplicate",
    "Copy the draft without responses, versions or grants.",
    FORM,
    permission="view",
    fields={"pk": PK},
    routes=(PREFIX + "duplicate",),
    authorize=lambda ma, request, obj: require_permission(ma, request, "add"),
)
def duplicate(inv):
    return Plan({"source": str(inv.obj)}, lambda: {"pk": str(copies.duplicate_form(inv.obj, inv.ctx.user).pk)})


@register_operation(
    "forms.import",
    "Import a JSON design into a new draft.",
    FORM,
    permission="add",
    fields={"file": FILE, "slug": TEXT},
    optional=("slug",),
    routes=(PREFIX + "import",),
)
def import_design(inv):
    form = copies.ImportForm({"slug": inv.params.get("slug", "")}, {"file": upload(inv.params["file"])})
    if not form.is_valid():
        raise ToolError(str(form.errors.get_json_data()))
    data = dict(form.cleaned_data["file"])
    if form.cleaned_data["slug"].strip():
        data["slug"] = form.cleaned_data["slug"]

    def commit():
        try:
            return {"pk": str(copies.import_form(data, inv.ctx.user).pk)}
        except copies.FormImportError as exc:
            raise ToolError(" ".join(copies._import_errors(exc))) from exc

    return Plan({"design": data}, commit)


def lifecycle_plan(name, inv):
    blocker = lifecycle.BLOCKED[name](inv.obj)
    if blocker:
        raise ToolError(blocker)
    expected = inv.params.get("draft_revision")
    if name == "publish" and expected != inv.obj.draft_revision:
        raise ToolError(lifecycle.STALE_PUBLISH)
    inv.ctx.bind_state(lifecycle.is_scheduling(inv.obj))

    def commit():
        try:
            return {"message": lifecycle.apply_lifecycle(name, inv.obj, inv.ctx.user, expected)}
        except lifecycle.LifecycleError as exc:
            raise ToolError(" ".join(lifecycle.error_lines(inv.obj, exc))) from exc

    return Plan(
        {
            "form": str(inv.obj),
            "revision": inv.obj.draft_revision,
            "scheduled": name == "publish" and lifecycle.is_scheduling(inv.obj),
            "opens_at": inv.obj.opens_at,
        },
        commit,
    )


for name in lifecycle.BLOCKED:
    fields = {"pk": PK}
    if name == "publish":
        fields["draft_revision"] = {"type": "integer"}
    register_operation(
        f"forms.{name}",
        f"{name.title()} a form with the publish grant.",
        FORM,
        permission="view",
        fields=fields,
        routes=(PREFIX + name,),
        authorize=partial(grant, "publish"),
    )(partial(lifecycle_plan, name))


@register_operation(
    "forms.delete",
    "Delete a form after checking responses, files and placements.",
    FORM,
    permission="view",
    fields={"pk": PK},
    authorize=may_delete,
)
def remove(inv):
    reasons = delete.blockers(inv.obj)
    if reasons:
        raise ToolError(" ".join(reasons))

    def commit():
        blocked = delete._delete(inv.obj, inv.ctx.user)
        if blocked:
            raise ToolError(" ".join(blocked))
        return {"deleted": True}

    return Plan({"form": str(inv.obj)}, commit)
