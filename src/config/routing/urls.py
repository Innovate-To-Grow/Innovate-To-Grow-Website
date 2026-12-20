"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from django.urls import include, path
from django.views.static import serve as static_serve

from apps.authn.views.admin.login import AdminLoginView
from apps.authn.views.admin.login.send_verification import AdminSendVerificationChallengeView
from apps.cms.views import LayoutAPIView, ThemeStylesheetView, sitemap_xml
from apps.core.legacy_view import get_legacy_view_urls
from apps.core.middleware import csp_report
from apps.core.views import MaintenanceBypassView, robots_txt, root_index

# Customize Django Admin
admin.site.site_header = "Innovate To Grow Admin"
admin.site.site_title = "I2G Admin"
admin.site.index_title = "Welcome to I2G Admin"

urlpatterns = [
    # root → API index
    path("", root_index, name="root-index"),
    # robots.txt
    path("robots.txt", robots_txt, name="robots-txt"),
    # sitemap.xml
    path("sitemap.xml", sitemap_xml, name="sitemap-xml"),
    # custom admin login (before admin.site.urls to override default)
    path("admin/login/", AdminLoginView.as_view(), name="admin-login"),
    path(
        "admin/send-verification/challenge/",
        AdminSendVerificationChallengeView.as_view(),
        name="admin-send-verification-challenge",
    ),
    # admin site
    path("admin/", admin.site.urls),
    # maintenance bypass
    path("maintenance/bypass/", MaintenanceBypassView.as_view(), name="maintenance-bypass"),
    # CSP violation report endpoint (logged to console)
    path("csp-report/", csp_report, name="csp-report"),
    # layout (menus, footer)
    path("layout/", LayoutAPIView.as_view(), name="layout-data"),
    # Site Settings design tokens + custom CSS (render-blocking, linked from index.html)
    path("layout/theme.css", ThemeStylesheetView.as_view(), name="layout-theme"),
    # event
    path("event/", include("apps.event.urls")),
    # news
    path("news/", include("apps.cms.urls.news")),
    # projects
    path("projects/", include("apps.projects.urls")),
    # ckeditor 5
    path("ckeditor5/", include("django_ckeditor_5.urls")),
    # cms
    path("cms/", include("apps.cms.urls.cms")),
    # dynamic forms (public form definitions, submissions, uploads, form-scoped verification)
    path("dynamic-forms/", include("apps.dynamic_forms.urls")),
    # authn
    path("authn/", include("apps.authn.urls")),
    # analytics
    path("analytics/", include("apps.cms.urls.analytics")),
    # mail (magic login links)
    path("mail/", include("apps.mail.urls")),
    # remote MCP server for AI clients (OAuth 2.1 + /mcp, /.well-known/oauth-*) acting as an approving Admin
    path("", include("apps.mcp_server.urls")),
    # public, visitor-facing AI assistant (tool-free, read-only)
    path("assistant/", include("apps.system_intelligence.urls")),
    # private, CloudFront-gated read-only gateway to the retired Flask site
    path("legacy-view/", include((get_legacy_view_urls(), "legacy_view"))),
]

handler400 = "apps.core.views.custom_400"
handler403 = "apps.core.views.custom_403"
handler404 = "apps.core.views.custom_404"

if settings.DEBUG:
    urlpatterns += [
        path(
            "assets/<path:path>",
            static_serve,
            {"document_root": settings.BASE_DIR.parent / "pages" / "public" / "assets"},
        )
    ]
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += staticfiles_urlpatterns()
