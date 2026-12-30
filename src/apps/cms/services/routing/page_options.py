"""Labels for the fixed route pickers. Content can rename a choice without registering a new route."""

from apps.cms.app_routes import APP_PAGE_ROUTES, EMBEDDABLE_APP_ROUTES
from apps.cms.models import AppPageContent, CMSPage


def app_page_options(*, embed=False):
    routes = EMBEDDABLE_APP_ROUTES if embed else APP_PAGE_ROUTES
    app_urls = {route["url"] for route in APP_PAGE_ROUTES}
    titles = dict(AppPageContent.objects.filter(route__in=app_urls).values_list("route", "title"))
    cms_urls = {route["url"] for route in routes} - app_urls
    if cms_urls:
        titles.update(CMSPage.objects.filter(route__in=cms_urls, status="published").values_list("route", "title"))
    return [{**route, "title": titles.get(route["url"], route["title"])} for route in routes]
