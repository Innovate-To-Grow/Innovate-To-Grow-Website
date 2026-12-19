"""Where a form is placed: server-side verification of a submission's source, and the pages that reference a form.

A respondent's client says where the form was shown (``{"kind": "page", "route", "sort_order"}`` or
``{"kind": "standalone"}``). The server never trusts it blindly: the route must belong to a PUBLISHED CMS page (the
configured homepage for "/") that has a ``dynamic_form`` block for this form at that sort order, and the standalone
page must be enabled on the form. Responses keep the page, block id, route and title as snapshots.
"""

import uuid
from dataclasses import dataclass

from ...constants import BLOCK_TYPE, SourceKind

MAX_ROUTE_LENGTH = 200


@dataclass(frozen=True)
class Placement:
    kind: str
    page: object | None
    block_id: uuid.UUID | None
    sort_order: int | None
    route: str
    title: str


def _block_slug(block) -> str:
    data = block.data if isinstance(block.data, dict) else {}
    value = data.get("form_slug")
    return value.strip().lower() if isinstance(value, str) else ""


def _published_page(route: str):
    from apps.cms.models import CMSPage, SiteSettings

    pages = CMSPage.objects.filter(status="published")
    if route == "/":
        # The homepage served at "/" is the selected page, falling back to the published "/" page (CMSHomepageView).
        homepage_id = SiteSettings.objects.filter(pk=1).values_list("homepage_page_id", flat=True).first()
        page = pages.filter(pk=homepage_id).first() if homepage_id else None
        if page is not None:
            return page
    return pages.filter(route=route).first()


def _page_placement(form, source):
    from apps.cms.models import CMSBlock
    from apps.cms.models.content.cms.cms_page import normalize_cms_route

    route, sort_order = source.get("route"), source.get("sort_order")
    if not isinstance(route, str) or not route.strip() or len(route) > MAX_ROUTE_LENGTH:
        return None
    if isinstance(sort_order, bool) or not isinstance(sort_order, int):
        return None
    normalized = normalize_cms_route(route.split("?", 1)[0].split("#", 1)[0])
    page = _published_page(normalized)
    if page is None:
        return None
    blocks = CMSBlock.objects.filter(page=page, block_type=BLOCK_TYPE, sort_order=sort_order).order_by("pk")
    block = next((candidate for candidate in blocks if _block_slug(candidate) == form.slug), None)
    if block is None:
        return None
    return Placement(
        kind=SourceKind.PAGE.value,
        page=page,
        block_id=block.pk,
        sort_order=block.sort_order,
        route=normalized,
        title=page.title,
    )


def resolve_placement(form, source):
    """The verified ``Placement`` of a submission, or ``None`` when ``source`` does not match a live placement."""
    if not isinstance(source, dict):
        return None
    kind = source.get("kind")
    if kind == SourceKind.STANDALONE:
        if not form.allow_standalone_page:
            return None
        version = form.published_version
        title = version.schema.get("title") if version is not None else None
        return Placement(
            kind=SourceKind.STANDALONE.value,
            page=None,
            block_id=None,
            sort_order=None,
            route=f"/forms/{form.slug}",
            title=title if isinstance(title, str) else form.title,
        )
    if kind == SourceKind.PAGE:
        return _page_placement(form, source)
    return None


def referencing_pages_by_slug() -> dict[str, list[dict]]:
    """Every page (any status) with a ``dynamic_form`` block, grouped by form slug: one query for admin lists."""
    from apps.cms.models import CMSBlock

    pages: dict[str, dict[str, dict]] = {}
    blocks = CMSBlock.objects.filter(block_type=BLOCK_TYPE).select_related("page")
    for block in blocks:
        slug = _block_slug(block)
        if not slug:
            continue
        page = block.page
        pages.setdefault(slug, {})[str(page.pk)] = {
            "page_id": str(page.pk),
            "title": page.title,
            "route": page.route,
            "status": page.status,
        }
    return {slug: sorted(found.values(), key=lambda entry: entry["route"]) for slug, found in pages.items()}


def referencing_pages(form) -> list[dict]:
    """The pages (any status) that place ``form``: ``[{"page_id", "title", "route", "status"}]``, by route."""
    from apps.cms.models import CMSBlock

    found: dict[str, dict] = {}
    blocks = CMSBlock.objects.filter(block_type=BLOCK_TYPE, data__form_slug=form.slug).select_related("page")
    for block in blocks:
        page = block.page
        found[str(page.pk)] = {"page_id": str(page.pk), "title": page.title, "route": page.route, "status": page.status}
    return sorted(found.values(), key=lambda entry: entry["route"])


def live_url(form) -> str | None:
    """The first published page (by route) that places ``form``, anchored to its first instance there, else ``None``.

    The public definition offers it to embeds of a form without a standalone page (the SPA's ``#dynamic-form-<slug>-<n>``
    instance anchor).
    """
    from apps.cms.models import CMSBlock

    blocks = (
        CMSBlock.objects.filter(block_type=BLOCK_TYPE, page__status="published", data__form_slug=form.slug)
        .select_related("page")
        .order_by("page__route", "sort_order", "pk")
    )
    block = next((candidate for candidate in blocks if _block_slug(candidate) == form.slug), None)
    if block is None:
        return None
    return f"{block.page.route}#dynamic-form-{form.slug}-{block.sort_order}"
