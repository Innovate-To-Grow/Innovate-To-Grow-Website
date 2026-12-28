"""Page tools: create a page and change its fields (publishing and unpublishing included), through the CMSPage admin.

They drive ``CMSPageAdmin`` the way its add and change views do (``get_form`` → ``is_valid`` → ``save_form`` →
``save_model`` → ``log_*``), so every admin rule applies: route conflicts, a read-only slug once published, the
redirect guard on unpublishing, ``keep_previous_url_as_redirect`` on a route change, and the admin history entry.
Taking a published page off the site or moving it to another URL needs an Admin's approval first (``gates``).
"""

from ..admin.related.confirmation import confirm_page, review_edits
from ..core import WRITE, Tool, ToolError, register
from ..core.admin_request import collected_messages
from . import gates
from .blocks import BLOCK_ENTRY
from .lookup import (
    EXPECTED_UPDATED_AT,
    check_expected_updated_at,
    find_page,
    page_admin_request,
    page_schema,
    serialize_page,
)
from .writes import PAGE_LABEL, form_error_text, page_write_result, snapshot_rows, store_blocks

PAGE_FIELDS = ("slug", "route", "title", "meta_description", "page_css_class", "status", "sort_order")
KEEP_REDIRECT = "keep_previous_url_as_redirect"
STATUS = {"type": "string", "enum": ["draft", "published", "archived"]}
FIELD_PROPERTIES = {
    "slug": {"type": "string"},
    "route": {"type": "string", "description": "Public path, e.g. /about."},
    "title": {"type": "string"},
    "meta_description": {"type": "string"},
    "page_css_class": {"type": "string"},
    "status": STATUS,
    "sort_order": {"type": "integer"},
}


def _form_data(values: dict, keep_redirect: bool) -> dict:
    data = {key: value for key, value in values.items() if value is not None}
    if keep_redirect:
        data[KEEP_REDIRECT] = "on"
    return data


def update_page(ctx, arguments):
    fields = arguments.get("fields")
    if not isinstance(fields, dict) or not fields:
        raise ToolError(f"fields must name at least one of: {', '.join(PAGE_FIELDS)}.")
    unknown = sorted(set(fields) - set(PAGE_FIELDS))
    if unknown:
        raise ToolError(f"Unknown page fields: {', '.join(unknown)}. Allowed: {', '.join(PAGE_FIELDS)}.")
    page = find_page(arguments, lock=True)
    check_expected_updated_at(page, arguments.get("expected_updated_at"))
    page_admin, request = page_admin_request(ctx, "change", page)
    readonly = set(page_admin.get_readonly_fields(request, page))
    if readonly & set(fields):
        raise ToolError(f"{', '.join(sorted(readonly & set(fields)))}: read-only for this page in I2G Admin.")
    form_fields = [name for name in PAGE_FIELDS if name not in readonly]
    form_class = page_admin.get_form(request, page, change=True, fields=[*form_fields, KEEP_REDIRECT])
    keep = arguments.get(KEEP_REDIRECT)
    if keep is None:  # what the change form pre-ticks: keep the old URL of a published page
        keep = form_class(instance=page).fields[KEEP_REDIRECT].initial
    current = {name: getattr(page, name) for name in form_fields}
    was = gates.page_state(page)
    form = form_class(data=_form_data({**current, **fields}, bool(keep)), instance=page)
    if not form.is_valid():
        raise ToolError(form_error_text(form))
    changed = [name for name in form_fields if current[name] != getattr(form.instance, name)]
    if not changed:
        return {"changed_fields": [], "messages": [], "page": serialize_page(page, blocks=False)}
    ctx.admin_review["page"] = was
    review_edits(ctx, form, fields)
    gates.page_change(ctx, page, was, keep)
    if page.status == "published":
        ctx.require_approval(
            ["Publishes changes on the public website."],
            {"route": page.route, "title": page.title, "fields": changed},
        )
    confirm_page(ctx, page_admin, request, form, created=False)
    routes = (was["route"], form.cleaned_data.get("route"))
    pending = ctx.begin_change("update", PAGE_LABEL, snapshot_rows(page.pk, routes), object_pk=page.pk)
    page = page_admin.save_form(request, form, change=True)
    page_admin.save_model(request, page, form, True)
    page_admin.log_change(request, page, page_admin.construct_change_message(request, form, []))
    ctx.finish_change(pending, snapshot_rows(page.pk, routes), object_repr=str(page))
    return {
        "changed_fields": changed,
        "messages": collected_messages(request),
        "page": serialize_page(page, blocks=False),
    }


def create_page(ctx, arguments):
    page_admin, request = page_admin_request(ctx, "add")
    form_class = page_admin.get_form(request, None, change=False, fields=list(PAGE_FIELDS))
    values = {"meta_description": "", "page_css_class": "", "status": "draft", "sort_order": 0}
    values.update({name: arguments[name] for name in PAGE_FIELDS if name in arguments})
    form = form_class(data=_form_data(values, False))
    if not form.is_valid():
        raise ToolError(form_error_text(form))
    if form.instance.status == "published":
        ctx.require_approval(
            ["Publishes a new page on the public website."],
            {"route": form.instance.route, "title": form.instance.title},
        )
    confirm_page(ctx, page_admin, request, form, created=True)
    page = page_admin.save_form(request, form, change=False)
    page_admin.save_model(request, page, form, False)
    warnings = store_blocks(page, arguments["blocks"]) if arguments.get("blocks") is not None else []
    page_admin.log_addition(request, page, page_admin.construct_change_message(request, form, [], add=True))
    pending = ctx.begin_change("create", PAGE_LABEL, [], object_pk=page.pk, object_repr=page)
    ctx.finish_change(pending, snapshot_rows(page.pk))
    return page_write_result(page, warnings=warnings, messages=collected_messages(request))


register(
    Tool(
        name="cms_update_page",
        title="Change a CMS page's settings",
        description=(
            "Change a CMS page's fields (slug, route, title, meta_description, page_css_class, status, sort_order) "
            "through the I2G Admin page form and its rules. Publish or unpublish a page by setting status to "
            "'published', 'draft' or 'archived' (a page that an active redirect points to must stay published). The "
            "slug is read-only once a page is published. When the route of a published page changes, its old URL "
            "becomes a 301 redirect unless keep_previous_url_as_redirect is false (default: as the admin form "
            "pre-ticks it, on for a published page other than /). Blocks are edited with the cms_*_block tools. "
            "Publishing or changing a live page needs full access and an Admin's approval: "
            "such a call first returns a preview and an approval_url, and runs when called again with the same "
            "arguments after the approval."
        ),
        handler=update_page,
        input_schema=page_schema(
            {
                "fields": {"type": "object", "properties": FIELD_PROPERTIES, "additionalProperties": False},
                KEEP_REDIRECT: {"type": "boolean"},
                "expected_updated_at": EXPECTED_UPDATED_AT,
            },
            required=["fields"],
        ),
        access=WRITE,
        open_world=True,
    ),
    Tool(
        name="cms_create_page",
        title="Create a CMS page",
        description=(
            "Create a CMS page (a draft unless status says otherwise) through the I2G Admin add form, optionally with "
            "its blocks (see cms_block_types). The route must be free (check it with cms_check_route)."
        ),
        handler=create_page,
        input_schema={
            "type": "object",
            "properties": {**FIELD_PROPERTIES, "blocks": {"type": "array", "items": BLOCK_ENTRY}},
            "required": ["slug", "route", "title"],
        },
        access=WRITE,
        open_world=True,
        destructive=False,
    ),
)
