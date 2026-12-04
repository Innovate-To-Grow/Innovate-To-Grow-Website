from typing import Any

from django.db import transaction

from apps.cms.models import CMSBlock, CMSPage
from apps.cms.services.embed.block_refs import plan_block_ids
from apps.cms.services.embed.widget_refs import pin_widget_refs, sync_widget_sort_orders
from apps.system_intelligence.models import SystemIntelligenceActionRequest
from apps.system_intelligence.services.query_tools.tool_modules.domains.helpers import _truncate

from ..comparison import build_cms_comparison, build_diff
from ..engine.context import current_conversation, current_user, current_user_id
from ..engine.exceptions import ActionRequestError
from ..orm import assert_snapshot_unchanged, check_model_permission
from ..requests.serialization import proposal_tool_response
from .helpers import (
    assign_cms_page_fields,
    build_cms_page_proposal,
    find_cms_page,
    serialize_cms_page,
    validate_cms_page_payload,
)
from .preview import clear_cms_cache, create_cms_blocks


def get_cms_page_detail(page_id: str | None = None, slug: str | None = None, route: str | None = None) -> str:
    """Return CMS page fields and blocks for a page targeted by ID, slug, or route."""
    page = find_cms_page(page_id=page_id, slug=slug, route=route)
    if page is None:
        raise ActionRequestError("CMS page not found.")
    import json

    from django.core.serializers.json import DjangoJSONEncoder

    return _truncate(json.dumps(serialize_cms_page(page), indent=2, cls=DjangoJSONEncoder))


def propose_cms_page_update(
    page_id: str | None = None,
    slug: str | None = None,
    route: str | None = None,
    page_fields: dict[str, Any] | None = None,
    blocks: list[dict[str, Any]] | None = None,
    summary: str | None = None,
) -> dict[str, Any]:
    """Create a pending CMS page update action and authenticated preview."""
    conversation = current_conversation()
    check_model_permission(current_user(), CMSPage, "view")
    page = find_cms_page(page_id=page_id, slug=slug, route=route)
    before = serialize_cms_page(page) if page else {}
    proposed = build_cms_page_proposal(page, page_fields or {}, blocks)
    comparison = build_cms_comparison(before, proposed)
    # Embed widgets that would lose a block (a proposed block list that drops it or leaves its id out).
    _block_ids, warnings = plan_block_ids(page, proposed.get("blocks") or []) if page else (None, [])
    action = SystemIntelligenceActionRequest.objects.create(
        conversation=conversation,
        created_by_id=current_user_id(),
        action_type=SystemIntelligenceActionRequest.ACTION_CMS_PAGE_UPDATE,
        target_app_label="cms",
        target_model="CMSPage",
        target_pk=str(page.pk) if page else "",
        target_repr=page.title if page else proposed.get("title", "New CMS page"),
        title=f"Update CMS page: {proposed.get('title', proposed.get('route', 'Untitled'))}",
        summary=summary or "Review the generated CMS page preview before applying this change.",
        payload={"page": proposed, "comparison": comparison, "apply_warnings": warnings},
        before_snapshot=before,
        after_snapshot=proposed,
        diff=build_diff(before, proposed),
    )
    return proposal_tool_response(action, "CMS page change is ready for review. Open the preview before approving.")


def apply_cms_page_update(action: SystemIntelligenceActionRequest) -> None:
    proposed = action.payload.get("page")
    if not isinstance(proposed, dict):
        raise ActionRequestError("Invalid CMS page action payload.")
    page = CMSPage.objects.select_for_update().filter(pk=action.target_pk).first() if action.target_pk else None
    if action.target_pk and page is None:
        raise ActionRequestError("CMS page no longer exists; review a fresh proposal before applying this change.")
    if page is not None:
        # The parent row is the shared mutex for every CMS block mutation. Lock
        # existing children too so the snapshot and destructive replacement
        # cover the exact rows reviewed by the approver.
        list(CMSBlock.objects.select_for_update().filter(page=page).order_by("sort_order"))
        assert_snapshot_unchanged(action.before_snapshot, _current_snapshot(action.before_snapshot, page), "CMS page")
    validate_cms_page_payload(proposed, page)
    old_route = page.route if page else ""
    page = page or CMSPage()
    blocks = proposed.get("blocks", [])
    # A proposed block that carries an existing block's id keeps it, so the page's embed widgets keep showing it.
    if page.pk:
        pin_widget_refs(page.pk)
    block_ids, warnings = plan_block_ids(page, blocks)
    assign_cms_page_fields(page, proposed)
    page.full_clean()
    page.save()
    CMSBlock.objects.filter(page=page).delete()
    create_cms_blocks(page, blocks, block_ids)
    sync_widget_sort_orders(page.pk)
    action.payload = {**action.payload, "apply_warnings": warnings}
    action.target_pk = str(page.pk)
    action.target_repr = page.title
    transaction.on_commit(lambda: clear_cms_cache(old_route, page.route, action.preview_token))


def _current_snapshot(before: dict[str, Any], page: CMSPage) -> dict[str, Any]:
    """The page as a proposal snapshot shows it; a proposal made before blocks carried ids compares without them."""
    current = serialize_cms_page(page)
    before_blocks = before.get("blocks") if isinstance(before, dict) else None
    if isinstance(before_blocks, list) and not any(isinstance(b, dict) and "id" in b for b in before_blocks):
        current["blocks"] = [{k: v for k, v in block.items() if k != "id"} for block in current["blocks"]]
    return current
