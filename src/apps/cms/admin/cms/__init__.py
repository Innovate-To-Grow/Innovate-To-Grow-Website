from .cms_asset import CMSAssetAdmin
from .cms_page import CMSPageAdmin
from .embed.allowed_host import CMSEmbedAllowedHostAdmin
from .embed.widget import CMSEmbedWidgetAdmin
from .events.archive import EventArchiveAdmin
from .route_redirect import RouteRedirectAdmin
from .sponsors import SponsorAdmin

__all__ = [
    "CMSAssetAdmin",
    "CMSEmbedAllowedHostAdmin",
    "CMSEmbedWidgetAdmin",
    "CMSPageAdmin",
    "EventArchiveAdmin",
    "RouteRedirectAdmin",
    "SponsorAdmin",
]
