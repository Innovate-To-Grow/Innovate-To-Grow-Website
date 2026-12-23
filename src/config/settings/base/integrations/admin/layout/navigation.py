"""Unfold sidebar navigation. Its request-dependent visibility callbacks are in ``visibility``."""

from ..sections.dynamic_forms import FORMS_LINK, is_dynamic_forms
from ..sections.mcp_server import MCP_SIDEBAR_ITEM
from ..sections.system_intelligence import SYSTEM_INTELLIGENCE_SECTION
from .visibility import (
    _SENDING_METHOD_PATH,
    _can_open_legacy_viewer,
    _helpdesk_link,
    _is_admin,
    _is_email_sending_method,
    _is_mail_delivery_operations,
    _is_service_credentials,
)

SIDEBAR = {
    "show_search": True,
    "navigation": [
        {
            "title": "Content Management System",
            "permission": _is_admin,
            "items": [
                {"title": "Page Content", "link": "/admin/cms/cmspage/", "permission": _is_admin},
                {
                    "title": "Route Redirects",
                    "link": "/admin/cms/routeredirect/",
                    "permission": _is_admin,
                },
                {"title": "News Management", "link": "/admin/cms/newsarticle/", "permission": _is_admin},
                {"title": "Page Analytics", "link": "/admin/cms/pageview/", "permission": _is_admin},
                {"title": "Dynamic Forms", "link": FORMS_LINK, "permission": _is_admin, "active": is_dynamic_forms},
            ],
        },
        {
            "title": "Events",
            "permission": _is_admin,
            "items": [
                {"title": "Events & Registrations", "link": "/admin/event/event/", "permission": _is_admin},
                {
                    "title": "Current Projects & Schedule",
                    "link": "/admin/event/currentprojectschedule/",
                    "permission": _is_admin,
                },
            ],
        },
        {
            "title": "Projects",
            "permission": _is_admin,
            "items": [
                {"title": "Projects", "link": "/admin/projects/project/", "permission": _is_admin},
                {
                    "title": "Project Resources",
                    "link": "/admin/projects/pastprojectssheetconfig/",
                    "permission": _is_admin,
                },
            ],
        },
        {
            "title": "Members & Authentication",
            "permission": _is_admin,
            "items": [
                {"title": "Members", "link": "/admin/authn/member/", "permission": _is_admin},
                {"title": "Emails & Phones", "link": "/admin/authn/contactemail/", "permission": _is_admin},
                {
                    "title": "Admin Invitations",
                    "link": "/admin/authn/admininvitation/",
                    "permission": _is_admin,
                },
            ],
        },
        {
            "title": "Broadcast Delivery",
            "permission": _is_admin,
            "items": [
                {
                    "title": "Delivery Operations",
                    "link": "/admin/mail/email-monitoring/",
                    "permission": _is_admin,
                    "active": _is_mail_delivery_operations,
                },
                {
                    "title": "Email Sending Method",
                    "link": _SENDING_METHOD_PATH,
                    "permission": _is_admin,
                    "active": _is_email_sending_method,
                },
                {"title": "Broadcast Campaigns", "link": "/admin/mail/emailcampaign/", "permission": _is_admin},
                {
                    "title": "Inbox",
                    "link": "/admin/mail/inbox/",
                    "permission": _is_admin,
                    # Unread mail across every connected inbox account, from the background poller.
                    "badge": "apps.mail.admin.inbox.badge.inbox_unread_badge",
                },
            ],
        },
        {
            "title": "Helpdesk",
            "permission": _is_admin,
            # Tickets awaiting a staff reply (every Admin works every ticket): the "Awaiting Reply" view lists them.
            "badge": "apps.helpdesk.admin.tickets.filters.awaiting_reply_badge",
            "items": [
                _helpdesk_link("Queue", "ticket"),
                _helpdesk_link("Settings", "helpdesksettings"),
            ],
        },
        SYSTEM_INTELLIGENCE_SECTION,
        {
            "title": "Site Settings",
            "permission": _is_admin,
            "items": [
                {
                    "title": "Site Maintenance Control",
                    "link": "/admin/core/sitemaintenancecontrol/",
                    "permission": _is_admin,
                },
                {
                    "title": "Service Credentials",
                    "link": "/admin/core/awscredentialconfig/",
                    "permission": _is_admin,
                    "active": _is_service_credentials,
                },
                {"title": "Request Limits", "link": "/admin/core/request-limits/", "permission": _is_admin},
                MCP_SIDEBAR_ITEM,
                {
                    "title": "Legacy Viewer",
                    "link": "/admin/legacy-view/",
                    "permission": _can_open_legacy_viewer,
                },
                {"title": "Admin Log", "link": "/admin/admin/logentry/", "permission": _is_admin},
            ],
        },
        {
            # State the system keeps for itself, not content or settings an Admin edits. Last, so no other entry moves.
            "title": "Developer Tools",
            "permission": _is_admin,
            "items": [
                {"title": "Background Jobs", "link": "/admin/core/backgroundjob/", "permission": _is_admin},
                {"title": "Encryption Keys", "link": "/admin/authn/rsakeypair/", "permission": _is_admin},
                {
                    "title": "Token Blacklist",
                    "link": "/admin/token_blacklist/outstandingtoken/",
                    "permission": _is_admin,
                },
            ],
        },
    ],
}
