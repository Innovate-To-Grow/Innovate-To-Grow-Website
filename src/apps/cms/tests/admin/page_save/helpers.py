"""Shared set-up for the CMS page save tests: an Admin session and the form the page editor posts."""

import json

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.cms.services.sanitization.embed_hosts import invalidate_cache
from apps.event.tests.helpers import make_admin


def stored_blocks_payload(page):
    """What the block editor posts back for blocks it did not touch: the stored blocks, as it received them."""
    return [
        {"block_type": b.block_type, "sort_order": b.sort_order, "admin_label": b.admin_label, "data": b.data}
        for b in page.blocks.order_by("sort_order")
    ]


def page_form_data(page, blocks, **overrides):
    data = {
        "slug": page.slug,
        "route": page.route,
        "title": page.title,
        "meta_description": page.meta_description or "",
        "page_css_class": page.page_css_class or "",
        "status": page.status,
        "sort_order": page.sort_order,
        "blocks_json": json.dumps(blocks),
        "_save": "Save",
    }
    data.update(overrides)
    return data


class PageSaveTestCase(TestCase):
    def setUp(self):
        cache.clear()
        invalidate_cache()
        self.client.force_login(make_admin(email="page-save-admin@example.com"))

    @staticmethod
    def change_url(page):
        return reverse("admin:cms_cmspage_change", args=[page.pk])
