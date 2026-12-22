from django.contrib import admin
from django.urls import path

from .dashboard import usage_dashboard_data_view, usage_dashboard_view

# (path, view, URL name), in match order.
_ROUTES = (
    ("system-intelligence/usage/", usage_dashboard_view, "system_intelligence_usage_dashboard"),
    ("system-intelligence/usage/data/", usage_dashboard_data_view, "system_intelligence_usage_data"),
)


def get_system_intelligence_urls():
    """Return URL patterns for the System Intelligence admin views (the usage dashboard)."""
    return [path(route, admin.site.admin_view(view), name=name) for route, view, name in _ROUTES]
