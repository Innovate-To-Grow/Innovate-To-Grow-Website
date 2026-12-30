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
    EventArchiveAdmin,
    RouteRedirectAdmin,
    SponsorAdmin,
)
from .layout.app_page_content import AppPageContentAdmin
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
    "AppPageContentAdmin",
    "CustomCssRevisionAdmin",
    # CMS
    "CMSPageAdmin",
    "EventArchiveAdmin",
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
