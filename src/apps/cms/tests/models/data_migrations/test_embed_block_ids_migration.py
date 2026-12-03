"""Migration 0033 fills CMSEmbedWidget.block_ids from block_sort_orders through the page's current blocks."""

import importlib

from django.apps import apps as django_apps
from django.core.cache import cache
from django.db.migrations import RunPython
from django.test import TestCase

from apps.cms.models import CMSBlock, CMSEmbedWidget, CMSPage

migration = importlib.import_module("apps.cms.migrations.0033_cmsembedwidget_block_ids")


class EmbedBlockIdsMigrationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.page = CMSPage.objects.create(slug="partners", route="/partners", title="Partners", status="published")
        self.blocks = [
            CMSBlock.objects.create(page=self.page, block_type="rich_text", sort_order=index, data={"body_html": "x"})
            for index in range(3)
        ]

    def _legacy_widget(self, slug, sort_orders, **extra):
        widget = CMSEmbedWidget.objects.create(slug=slug, page=self.page, **extra)
        CMSEmbedWidget.objects.filter(pk=widget.pk).update(block_ids=[], block_sort_orders=sort_orders)
        return widget

    def test_reverse_is_a_noop(self):
        operation = migration.Migration.operations[-1]
        self.assertIsInstance(operation, RunPython)
        self.assertIs(operation.code, migration.map_sort_orders_to_ids)
        self.assertIs(operation.reverse_code, RunPython.noop)

    def test_maps_sort_orders_to_block_ids_in_declared_order(self):
        widget = self._legacy_widget("sponsors", [2, 0, 7, "x"])

        migration.map_sort_orders_to_ids(django_apps, None)

        widget.refresh_from_db()
        self.assertEqual(widget.block_ids, [str(self.blocks[2].pk), str(self.blocks[0].pk)])
        self.assertEqual(widget.block_sort_orders, [2, 0, 7, "x"])

    def test_leaves_mapped_app_route_and_unresolvable_widgets_alone(self):
        mapped = self._legacy_widget("mapped", [1])
        CMSEmbedWidget.objects.filter(pk=mapped.pk).update(block_ids=[str(self.blocks[0].pk)])
        missing = self._legacy_widget("missing", [9])
        route = CMSEmbedWidget.objects.create(slug="route", widget_type="app_route", app_route="/schedule")

        migration.map_sort_orders_to_ids(django_apps, None)

        self.assertEqual(CMSEmbedWidget.objects.get(pk=mapped.pk).block_ids, [str(self.blocks[0].pk)])
        self.assertEqual(CMSEmbedWidget.objects.get(pk=missing.pk).block_ids, [])
        self.assertEqual(CMSEmbedWidget.objects.get(pk=route.pk).block_ids, [])
