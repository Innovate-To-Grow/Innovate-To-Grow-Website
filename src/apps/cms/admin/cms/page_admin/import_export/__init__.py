import json

from django.contrib import messages
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import render

# The page admin imports export_pages_response from here.
from apps.cms.admin.cms.page_admin.import_export.export import export_pages_response as export_pages_response
from apps.cms.admin.cms.page_admin.import_export.persistence import _page_payload, replace_page_blocks, upsert_page
from apps.cms.models import BLOCK_TYPE_CHOICES, CMSBlock, CMSPage, validate_block_data
from apps.cms.services.embed.block_refs import plan_block_ids
from apps.cms.services.embed.widget_refs import pin_widget_refs, sync_widget_sort_orders


def render_json_import(
    admin_obj, request, *, title, template_name, pages_data=None, require_upload=False, validate_required=False
):
    context = {**admin_obj.admin_site.each_context(request), "title": title, "opts": admin_obj.model._meta}
    if pages_data is None:
        if request.method != "POST":
            return render(request, template_name, context)
        pages_data = load_uploaded_pages(request, context, template_name)
        if pages_data is None:
            return render(request, template_name, context)

    action = request.POST.get("action") if request.method == "POST" else None
    results = process_page_data(
        pages_data,
        action=action or "dry_run",
        default_status="published" if not require_upload else "draft",
        validate_required=validate_required,
    )

    if action == "execute":
        success_count = sum(1 for result in results if result.get("success"))
        error_count = sum(1 for result in results if result.get("errors"))
        if success_count:
            messages.success(request, f"Successfully imported {success_count} page(s).")

        if error_count:
            messages.warning(request, f"{error_count} page(s) had errors.")
        for result in results:
            for warning in result.get("warnings", []):
                messages.warning(request, f"{result.get('slug')}: {warning}")

    context.update(
        {
            "results": results,
            "total_pages": len(pages_data) if not require_upload else None,
            "is_dry_run": action != "execute",
            "has_results": action is not None if not require_upload else True,
        }
    )
    return render(request, template_name, context)


def load_uploaded_pages(request, context, template_name):
    json_file = request.FILES.get("json_file")
    if not json_file:
        messages.error(request, "Please select a JSON file to import.")
        return None
    try:
        bundle = json.loads(json_file.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        messages.error(request, f"Invalid JSON file: {exc}")
        return None
    if not isinstance(bundle, dict) or not isinstance(bundle.get("pages"), list):
        messages.error(request, "Invalid format: expected a JSON object with a 'pages' list.")
        return None
    return bundle["pages"]


def _import_page(page_data, existing, blocks_data, default_status) -> list[str]:
    """Write one page and replace its blocks atomically, locking an existing page and its blocks first.

    A block whose ``id`` is one of the page's blocks keeps it (embed widgets keep showing it); the result is the
    warnings for widget-referenced blocks the import removes."""
    with transaction.atomic():
        block_ids, warnings = None, []
        if existing is not None:
            existing = CMSPage.objects.select_for_update().get(pk=existing.pk)
            list(CMSBlock.objects.select_for_update().filter(page=existing))
            pin_widget_refs(existing.pk)
            block_ids, warnings = plan_block_ids(existing, blocks_data)
        page = upsert_page(page_data, existing, default_status)
        replace_page_blocks(page, blocks_data, block_ids)
        sync_widget_sort_orders(page.pk)
    return warnings


def process_page_data(pages_data, *, action, default_status, validate_required):
    block_type_keys = {choice[0] for choice in BLOCK_TYPE_CHOICES}
    results = []
    for position, page_data in enumerate(pages_data, start=1):
        if not isinstance(page_data, dict):
            error = f"Page #{position}: expected a JSON object."
            results.append({"slug": "", "title": "", "errors": [error], "action": "", "block_count": 0})
            continue
        result, blocks_data, existing = validate_page_data(
            page_data,
            block_type_keys,
            validate_required,
            default_status=default_status,
        )
        if not result["errors"] and action == "execute":
            try:
                result["warnings"] = _import_page(page_data, existing, blocks_data, default_status)
                result["success"] = True
            except Exception as exc:  # noqa: BLE001
                result["errors"].append(str(exc))
        results.append(result)
    if any(row.get("success") for row in results):
        transaction.on_commit(lambda: cache.delete("layout:data"))
    return results


def _block_errors(blocks, block_type_keys) -> list[str]:
    errors = []
    for index, block_data in enumerate(blocks):
        if not isinstance(block_data, dict):
            errors.append(f"Block #{index + 1}: expected a JSON object.")
            continue
        block_type = block_data.get("block_type", "")
        if not isinstance(block_type, str) or block_type not in block_type_keys:
            errors.append(f"Block #{index + 1}: unknown type '{block_type}'.")
            continue
        try:
            validate_block_data(block_type, block_data.get("data", {}))
        except ValidationError as exc:
            # The plain messages ("No dynamic form found with slug ... import it first"), not the list repr.
            errors.append(f"Block #{index + 1} ({block_type}): {' '.join(exc.messages)}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Block #{index + 1} ({block_type}): {exc}")
    return errors


def _model_errors(candidate) -> list[str]:
    try:
        candidate.full_clean()
    except ValidationError as exc:
        if hasattr(exc, "message_dict"):
            return [
                f"{field}: {message}"
                for field, field_messages in exc.message_dict.items()
                for message in field_messages
            ]
        return list(exc.messages)
    return []


_PAGE_TEXT_FIELDS = ("slug", "title", "route", "meta_description", "page_css_class", "status")


def _page_blocks(page_data):
    """The page's block list ("blocks": null counts as none) and the error for any other non-list value."""
    blocks = page_data.get("blocks")
    if blocks is None:
        return [], None
    if not isinstance(blocks, list):
        return [], "'blocks' must be a list of block objects."
    return blocks, None


def validate_page_data(page_data, block_type_keys, validate_required, default_status="draft"):
    slug = page_data.get("slug", "")
    title = page_data.get("title", "")
    route = page_data.get("route", "")
    blocks, blocks_error = _page_blocks(page_data)
    result = {"slug": slug, "title": title, "errors": [], "action": "", "block_count": len(blocks)}
    type_errors = [
        f"'{name}' must be text."
        for name in _PAGE_TEXT_FIELDS
        if page_data.get(name) is not None and not isinstance(page_data[name], str)
    ]
    result["errors"].extend(type_errors)
    if validate_required:
        result["errors"].extend(
            f"Missing '{name}'." for name, value in (("slug", slug), ("route", route), ("title", title)) if not value
        )
    if blocks_error:
        result["errors"].append(blocks_error)
    result["errors"].extend(_block_errors(blocks, block_type_keys))
    if type_errors:
        return result, blocks, None
    existing = CMSPage.objects.filter(slug=slug).first() if slug else None
    result["action"] = "update" if existing else "create"
    if slug and route and title:
        candidate = CMSPage.objects.get(pk=existing.pk) if existing else CMSPage()
        for field, value in _page_payload(page_data, default_status).items():
            setattr(candidate, field, value)
        result["errors"].extend(_model_errors(candidate))
    return result, blocks, existing
