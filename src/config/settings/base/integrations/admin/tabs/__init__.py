"""Unfold tab groups for related models and custom admin pages: one module per app, assembled here.

A group shows one row of tabs on the list page of every model in its ``models`` (or on the custom page its ``page``
names). Unfold lights a sidebar entry on every page of its group, so the sidebar carries one entry per group and that
entry's link is one of the group's tab links. The groups of an area that also owns sidebar entries or callbacks come
from ``sections``.
"""

from ..sections.developer_tools import DEVELOPER_TOOLS_TABS
from ..sections.dynamic_forms import DYNAMIC_FORMS_TABS
from ..sections.helpdesk import HELPDESK_TABS
from ..sections.mcp_server import MCP_SERVER_TABS
from ..sections.system_intelligence import SYSTEM_INTELLIGENCE_TABS
from .authn import AUTHN_TABS
from .cms import CMS_TABS
from .event import EVENT_TABS
from .mail import MAIL_TABS
from .projects import PROJECT_TABS
from .service_credentials import SERVICE_CREDENTIAL_TABS

TABS = [
    *HELPDESK_TABS,
    *DYNAMIC_FORMS_TABS,
    *SERVICE_CREDENTIAL_TABS,
    *EVENT_TABS,
    *AUTHN_TABS,
    *CMS_TABS,
    *PROJECT_TABS,
    *MAIL_TABS,
    *SYSTEM_INTELLIGENCE_TABS,
    *MCP_SERVER_TABS,
    *DEVELOPER_TOOLS_TABS,
]
