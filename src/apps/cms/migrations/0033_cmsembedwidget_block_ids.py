"""Let embed widgets name their blocks by id.

A blocks widget referenced CMSBlock.sort_order positions, and every page save renumbers the blocks, so inserting,
moving or deleting a block on the source page made the widget show another block or nothing. This adds
CMSEmbedWidget.block_ids and fills it from each widget's block_sort_orders through its page's blocks as they are now.
block_sort_orders stays for the rolling deploy (code without ids still reads it). The reverse leaves the data alone.
"""

from django.core.serializers.json import DjangoJSONEncoder
from django.db import migrations, models


def map_sort_orders_to_ids(apps, schema_editor):
    CMSEmbedWidget = apps.get_model("cms", "CMSEmbedWidget")
    CMSBlock = apps.get_model("cms", "CMSBlock")
    for widget in CMSEmbedWidget.objects.filter(widget_type="blocks").exclude(page_id=None):
        if widget.block_ids:
            continue
        orders = [order for order in (widget.block_sort_orders or []) if isinstance(order, int)]
        by_order = {}
        for block_id, sort_order in (
            CMSBlock.objects.filter(page_id=widget.page_id, sort_order__in=orders)
            .order_by("created_at")
            .values_list("id", "sort_order")
        ):
            by_order.setdefault(sort_order, str(block_id))
        ids = [by_order[order] for order in orders if order in by_order]
        if ids:
            widget.block_ids = list(dict.fromkeys(ids))
            widget.save(update_fields=["block_ids"])


class Migration(migrations.Migration):
    dependencies = [
        ("cms", "0032_prose_full_width"),
    ]

    operations = [
        migrations.AddField(
            model_name="cmsembedwidget",
            name="block_ids",
            field=models.JSONField(
                blank=True,
                db_default=[],
                default=list,
                encoder=DjangoJSONEncoder,
                help_text="CMSBlock ids to include, in declared order. They survive page saves that reorder blocks.",
            ),
        ),
        migrations.AlterField(
            model_name="cmsembedwidget",
            name="block_sort_orders",
            field=models.JSONField(
                blank=True,
                default=list,
                encoder=DjangoJSONEncoder,
                help_text="Pre-id reference: CMSBlock.sort_order values, used only while block_ids is empty.",
            ),
        ),
        migrations.RunPython(map_sort_orders_to_ids, migrations.RunPython.noop),
    ]
