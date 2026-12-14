"""
Pages app admin configuration.

Organized into modules by feature:
- layout/: Menu, HeaderLink, FooterContent, SiteSettings admin
- cms/: CMSPage admin (block editor, import/export, preview)
- news/: NewsArticle, NewsFeedSource, NewsSyncLog admin
- analytics/: PageView admin (read-only dashboard)
"""

from .analytics import PageViewAdmin
from .cms import (
    CMSAssetAdmin,
    CMSEmbedAllowedHostAdmin,
    CMSEmbedWidgetAdmin,
    CMSPageAdmin,
    RouteRedirectAdmin,
    SponsorAdmin,
)
from .layout.custom_css_revision import CustomCssRevisionAdmin
from .layout.footer_content import FooterContentAdmin
from .layout.header_link import HeaderLinkAdmin
from .layout.menu import MenuAdmin
from .layout.site_settings import SiteSettingsAdmin
from .news import NewsArticleAdmin, NewsFeedSourceAdmin, NewsSyncLogAdmin

__all__ = [
    # Layout
    "MenuAdmin",
    "FooterContentAdmin",
    "HeaderLinkAdmin",
    "SiteSettingsAdmin",
    "CustomCssRevisionAdmin",
    # CMS
    "CMSPageAdmin",
    "RouteRedirectAdmin",
    "CMSAssetAdmin",
    "CMSEmbedAllowedHostAdmin",
    "CMSEmbedWidgetAdmin",
    "SponsorAdmin",
    # News
    "NewsArticleAdmin",
    "NewsFeedSourceAdmin",
    "NewsSyncLogAdmin",
    # Analytics
    "PageViewAdmin",
]
