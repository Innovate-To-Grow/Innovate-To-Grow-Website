"""Helpdesk in the admin: its two tab groups.

The sidebar shows only Queue and Settings (at most one entry per tab group). The Queue tabs are the views of the
ticket list plus Ingest Problems; the Settings tabs are the configuration pages. Tickets have no owner
(I2G-HELPDESK-01), so there are no "My Tickets", "My Groups", "Unassigned" or "Assignment Groups" tabs.
"""

from urllib.parse import parse_qs

TICKETS_PATH = "/admin/helpdesk/ticket/"


def queue_view(name):
    """The tab's "active" callback for one view of the ticket list (the four views share one path). A ticket page
    lights the view it was opened from (the list's filters it carries in ``_changelist_filters``); an old assignee or
    group view lights the Queue."""

    def active(request):
        if not request.path.startswith(TICKETS_PATH):
            return False
        params = request.GET
        if "_changelist_filters" in params:
            params = {key: values[-1] for key, values in parse_qs(params["_changelist_filters"]).items()}
        if params.get("mail", "") == "automated":
            return name == "automated"
        if params.get("sla", "") == "breached":
            return name == "breached"
        if params.get("reply", "") == "awaiting":
            return name == "awaiting"
        return name == "queue"

    return active


def _view_tab(title, query, name):
    return {"title": title, "link": f"{TICKETS_PATH}{query}", "active": queue_view(name)}


HELPDESK_TABS = [
    {
        # The plain entry shows the tabs on the list; the detail one on a ticket's page too, where they light the
        # view it was opened from.
        "models": ["helpdesk.ticket", {"name": "helpdesk.ticket", "detail": True}, "helpdesk.ingestrecord"],
        "items": [
            _view_tab("Queue", "", "queue"),
            _view_tab("Awaiting Reply", "?reply=awaiting", "awaiting"),
            _view_tab("SLA Breached", "?sla=breached", "breached"),
            _view_tab("Automated & Spam", "?mail=automated&status=any", "automated"),
            {"title": "Ingest Problems", "link": "/admin/helpdesk/ingestrecord/"},
        ],
    },
    {
        "models": [
            "helpdesk.ticketcategory",
            "helpdesk.slatarget",
            "helpdesk.responsetemplate",
            {"name": "helpdesk.helpdesksettings", "detail": True},
        ],
        "items": [
            {"title": "Categories", "link": "/admin/helpdesk/ticketcategory/"},
            {"title": "SLA Targets", "link": "/admin/helpdesk/slatarget/"},
            {"title": "Response Templates", "link": "/admin/helpdesk/responsetemplate/"},
            {"title": "Settings", "link": "/admin/helpdesk/helpdesksettings/"},
        ],
    },
]
