from apps.cms.models import CMSPage, EventArchive
from apps.cms.services.routing.page_options import app_page_options
from apps.core.utils.json_helpers import safe_json


def build_route_editor_context():
    """Return route-editor JSON with app routes taking precedence over CMS routes.

    The templates print both values inside an inline <script>, so they are serialised with safe_json: a page title
    such as "</script><script>..." must not be able to end the script element.
    """
    app_routes = app_page_options()
    app_routes.extend(
        {"url": archive.route, "title": archive.title, "embeddable": False}
        for archive in EventArchive.objects.filter(is_active=True)
    )
    app_route_urls = {route["url"] for route in app_routes}
    cms_pages = list(CMSPage.objects.filter(status="published").order_by("title").values("route", "title"))
    cms_routes = [
        {"url": page["route"], "title": page["title"]} for page in cms_pages if page["route"] not in app_route_urls
    ]
    return {
        "app_routes_json": safe_json(app_routes),
        "cms_routes_json": safe_json(cms_routes),
    }
