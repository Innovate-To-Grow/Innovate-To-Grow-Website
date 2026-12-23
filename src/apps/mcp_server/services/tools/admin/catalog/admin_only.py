"""Admin buttons and pages and their corresponding operations, so ``describe_model`` can say where to go instead of leaving an AI to
guess. Each entry is ``(name, what it does, the MCP tool that does the same or the part named, or None)``.

tests/admin_tools/catalog/test_admin_only.py pins every custom admin URL of a model MCP reaches, so a new button or
page fails it until someone lists it here (or, for a JSON or file endpoint the admin's own pages call, there).
"""

SEND_OVER_MCP = "get_campaign_status, then send_{channel}_campaign (full access with campaign sends enabled)"
ADMIN_ONLY = {
    "mail.smsconfig": [
        ("Short /register link and QR code", "Downloads the registration QR code as SVG or PNG.", "sms.register_qr"),
    ],
    "projects.pastprojectssheetconfig": [
        (
            "Pull Project Resources",
            "Imports the past projects sheet.",
            "preview_past_projects_sync, then sync_past_projects",
        ),
        ("Auto-sync settings", "Sets how often to import project resources.", "past_projects.auto_sync"),
    ],
    "authn.contactphone": [
        ("Normalize Phones", "Previews and rewrites stored phone numbers into one format.", "member.normalize_phones"),
        ("Verify by SMS code", "Texts the number a code and marks it verified once the code is entered.", None),
    ],
    "authn.member": [
        (
            "Import Excel",
            "Creates members, with their emails and phones, from an Excel file after a review.",
            "members.stage, members.review and members.apply",
        ),
        ("Export Excel", "Downloads members as an Excel file.", "members.excel or find_members for individual records"),
        ("Login as Member", "Signs the admin in as the member.", None),
        (
            "Switch primary email",
            "Makes another of the member's emails the one they sign in and get mail with.",
            "member.switch_primary",
        ),
    ],
    "cms.newsfeedsource": [
        (
            "Sync all active feeds / Sync this feed",
            "Fetches the news feeds now and updates their articles.",
            "cms_sync_news_feeds",
        ),
    ],
    "cms.pageview": [
        ("IP lookup (page view dashboard)", "Looks up where a visitor's IP address is.", "analytics.geolocate"),
    ],
    "cms.sponsor": [
        (
            "Scan projects",
            "Adds sponsors and sponsor years for organizations named in current and past projects.",
            "cms_scan_project_sponsors",
        ),
    ],
    "event.checkin": [
        ("Scanner (Open Console)", "The check-in console that scans attendees' tickets.", "checkin.scan"),
        ("Export", "Downloads the check-in's records as an Excel file.", "checkin.export"),
    ],
    "event.currentprojectschedule": [
        (
            "Winners display",
            "Designs, previews and opens the winners display.",
            "get_winners_display, update_winners_display and schedule.winners_preview",
        ),
        (
            "Sync from Google Sheets / Pull",
            "Rebuilds the schedule from its Google Sheet now.",
            "preview_schedule_sync, then sync_project_schedule (full access with sheet syncs enabled)",
        ),
        (
            "Auto-sync settings",
            "Turns the schedule's automatic sync on or off and sets its interval.",
            "schedule.auto_sync",
        ),
    ],
    "event.event": [
        (
            "Registration Google Sheet > Manage sync",
            "Connects a registration Google Sheet to the event, and previews or runs its sync.",
            "registration.sheet_preview, registration.sheet_settings, registration.sheet_layout and sync_registration_sheet",
        ),
        (
            "Copy from existing Event",
            "Fills a new event's form from an existing event.",
            "event.copy_template and create_record",
        ),
    ],
    "event.eventregistration": [
        ("Send All Tickets", "Emails every registrant of one event their ticket.", "tickets.send"),
    ],
    "mail.emailcampaign": [
        ("Send Campaign", "Previews, confirms and sends the campaign.", SEND_OVER_MCP.format(channel="email")),
        (
            "Preview Email / Preview Recipients",
            "Shows the rendered email and who it goes to.",
            "campaign.email_preview",
        ),
        (
            "Import Gmail HTML",
            "Replaces the campaign body with a Gmail draft's HTML.",
            "campaign.gmail and campaign.gmail_import",
        ),
        ("Duplicate campaign", "Copies the campaign as a new draft.", "campaign.duplicate"),
        ("Delivery monitoring", "Opens Email Monitoring for the sent campaign.", "get_campaign_status"),
    ],
    "mail.smscampaign": [
        ("Send SMS Campaign", "Previews, confirms and sends the campaign.", SEND_OVER_MCP.format(channel="sms")),
        ("Preview SMS / Preview Recipients", "Shows the rendered text and who it goes to.", "campaign.sms_preview"),
    ],
    "projects.semester": [
        ("Import CSV", "Imports a semester's projects from a CSV file.", "projects.import"),
        ("Publish All", "Publishes every unpublished semester.", "projects.publish_all"),
    ],
}
ADMIN_ONLY_NOTE = (
    "Use over_mcp to find the matching tool or named workflow. Interactive sign-in and verification "
    "are available only in I2G Admin. See list_admin_capabilities for required authorizations."
)


def admin_only_features(model) -> dict | None:
    """What ``model``'s admin offers beyond its form and actions, for ``describe_model``."""
    features = ADMIN_ONLY.get(model._meta.label_lower)
    if not features:
        return None
    described = [
        {"name": name, "does": does, **({"over_mcp": over_mcp} if over_mcp else {})}
        for name, does, over_mcp in features
    ]
    return {"note": ADMIN_ONLY_NOTE, "features": described}
