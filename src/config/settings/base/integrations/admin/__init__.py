"""
Unfold admin settings assembled from the theme, the tab groups and the sidebar navigation.

  layout/   – branding (theme), the sidebar (navigation) and who sees each entry (visibility).
  tabs/     – the tab groups of related models and custom pages, one module per app.
  sections/ – what an area owns beyond plain entries: its tab groups, link constants and active callbacks.
"""

from .layout.navigation import SIDEBAR as _SIDEBAR
from .layout.theme import UNFOLD_THEME as _UNFOLD_THEME
from .tabs import TABS as _TABS

__all__ = ["UNFOLD"]

UNFOLD = {
    **_UNFOLD_THEME,
    "TABS": _TABS,
    "SIDEBAR": _SIDEBAR,
}
