from django.contrib import admin
from django.http import JsonResponse
from django.template.response import TemplateResponse

from apps.system_intelligence.services.usage_stats import get_dashboard_context


def usage_dashboard_view(request):
    """Render the site AI usage dashboard."""
    context = {
        **admin.site.each_context(request),
        "title": "Usage Dashboard",
        "page_title": "Site AI Usage",
        **get_dashboard_context(),
    }
    return TemplateResponse(request, "admin/system_intelligence/usage_dashboard.html", context)


def usage_dashboard_data_view(request):
    """Return the dashboard context as JSON (used by the Refresh button)."""
    force = request.GET.get("force") == "1"
    return JsonResponse(get_dashboard_context(force=force))
