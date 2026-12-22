from apps.cms.app_routes import APP_ROUTES
from apps.cms.models import CMSPage
from apps.core.utils.json_helpers import safe_json


def build_route_editor_context():
    """Return route-editor JSON with app routes taking precedence over CMS routes.

    The templates print both values inside an inline <script>, so they are serialised with safe_json: a page title
    such as "</script><script>..." must not be able to end the script element.
    """
    app_routes = list(APP_ROUTES)
    app_route_urls = {route["url"] for route in app_routes}
    cms_pages = list(CMSPage.objects.filter(status="published").order_by("title").values("route", "title"))
    cms_routes = [
        {"url": page["route"], "title": page["title"]} for page in cms_pages if page["route"] not in app_route_urls
    ]
    return {
        "app_routes_json": safe_json(app_routes),
        "cms_routes_json": safe_json(cms_routes),
    }
