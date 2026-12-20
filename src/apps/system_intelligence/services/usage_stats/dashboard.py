"""Cache the site dashboard briefly, rolling over at midnight in the site's timezone."""

import logging

from django.core.cache import cache
from django.db import DatabaseError
from django.utils import timezone

from .site import compute_site_usage

logger = logging.getLogger(__name__)


def get_dashboard_context(force=False):
    today = timezone.localdate(timezone=timezone.get_default_timezone())
    key = f"assistant:usage:site:v1:{today}"
    usage = None if force else cache.get(key)
    if usage is None:
        try:
            usage = compute_site_usage(today)
        except DatabaseError:
            logger.exception("Could not load site AI usage")
            return {"usage": {"available": False}}
        cache.set(key, usage, 60)
    return {"usage": usage}
