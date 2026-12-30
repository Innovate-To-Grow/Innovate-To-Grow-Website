"""Move the former presentation defaults into existing records without overwriting edits."""

import re

from django.core.cache import cache
from django.db import migrations, transaction

CONTACT_INTRO = "For any questions, comments, or inquiries about the Innovate to Grow program, please reach out to us:"
BLOCK_DEFAULTS = {
    "contact_info": {"intro": CONTACT_INTRO},
    "proposal_cards": {
        "background_label": "Background",
        "problem_label": "Problem",
        "objectives_label": "Objectives",
        "expand_label": "Read",
        "collapse_label": "Hide",
        "open_first": True,
    },
    "sponsor_wall": {"year_heading": "{year} Sponsors"},
}


def preserve_content(apps, schema_editor):
    alias = schema_editor.connection.alias
    menus = apps.get_model("cms", "Menu").objects.using(alias)
    settings = apps.get_model("cms", "SiteSettings").objects.using(alias)
    blocks = apps.get_model("cms", "CMSBlock").objects.using(alias)
    footers = apps.get_model("cms", "FooterContent").objects.using(alias)

    # Reproduce the old SPA's name-based choice once. A rename now keeps the selection by primary key.
    active = list(menus.filter(is_active=True).order_by("display_name", "name"))
    if active:
        selected = next(
            (m for name in ("main-nav", "main_nav", "main", "default") for m in active if m.name.lower() == name),
            None,
        )
        if selected is None:
            ordered = sorted(active, key=lambda menu: menu.name.lower())
            selected = next(
                (m for m in ordered if not re.search("footer|sidebar|side[-_]nav", m.name, re.I)), ordered[0]
            )
        site, _ = settings.get_or_create(pk=1)
        if not site.header_menu_id:
            settings.filter(pk=1).update(header_menu_id=selected.pk)

    # Historical models do not run the page or layout invalidation signals.
    cache_keys = {"layout:data", "layout.footer_content.active", "layout.footer_content.active:v2"}
    existing = (
        blocks.filter(block_type__in=BLOCK_DEFAULTS).select_related("page").only("block_type", "data", "page__route")
    )
    for block in existing.iterator():
        if not isinstance(block.data, dict):
            continue
        data = {**BLOCK_DEFAULTS[block.block_type], **block.data}
        if data != block.data:
            blocks.filter(pk=block.pk).update(data=data)
            cache_keys.update(("cms:homepage", f"cms:page:{block.page.route}"))

    # Previously the final column was always an address with a visually hidden heading and social icons.
    for footer in footers.all().iterator():
        content = footer.content
        columns = content.get("columns") if isinstance(content, dict) else None
        if not isinstance(columns, list) or not columns or not isinstance(columns[-1], dict):
            continue
        columns[-1].setdefault("hide_title", True)
        if not any(isinstance(c, dict) and "show_social_links" in c for c in columns):
            columns[-1]["show_social_links"] = True
        footers.filter(pk=footer.pk).update(content=content)

    transaction.on_commit(lambda: cache.delete_many(cache_keys), using=alias)


class Migration(migrations.Migration):
    dependencies = [("cms", "0038_editable_site_identity")]

    # Do not strip editorial fields on rollback: they may since have been changed by an editor.
    operations = [migrations.RunPython(preserve_content, migrations.RunPython.noop)]
