"""Build a validated asset for the page picker or for a reviewed MCP upload, without writing to storage."""

import os

from apps.cms.models import CMSAsset


def prepare_asset(uploaded, name=None):
    default = os.path.splitext(uploaded.name or "")[0] or uploaded.name or "CMS Asset"
    asset = CMSAsset(name=(name or default).strip()[:200] or "CMS Asset", file=uploaded)
    asset.full_clean()
    return asset
