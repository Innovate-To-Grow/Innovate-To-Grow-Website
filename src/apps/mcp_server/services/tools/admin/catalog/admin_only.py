"""Buttons and pages that only I2G Admin has, so ``describe_model`` can say where to go instead of leaving an AI to
guess. Each entry is ``(name, what it does, the MCP tool that does the same or the part named, or None)``.

tests/admin_tools/catalog/test_admin_only.py pins every custom admin URL of a model MCP reaches, so a new button or
page fails it until someone lists it here (or, for a JSON or file endpoint the admin's own pages call, there).
"""

SEND_OVER_MCP = "get_campaign_status, then send_{channel}_campaign (full access with campaign sends enabled)"
ADMIN_ONLY = {
    "authn.contactphone": [
        ("Normalize Phones", "Previews and rewrites stored phone numbers into one format.", None),
        ("Verify by SMS code", "Texts the number a code and marks it verified once the code is entered.", None),
    ],
    "authn.member": [
        ("Import Excel", "Creates members, with their emails and phones, from an Excel file after a review.", None),
        ("Export Excel", "Downloads members as an Excel file.", "search_records or find_members (to read them)"),
        ("Login as Member", "Signs the admin in as the member.", None),
        ("Switch primary email", "Makes another of the member's emails the one they sign in and get mail with.", None),
    ],
    "cms.newsfeedsource": [
        (
            "Sync all active feeds / Sync this feed",
            "Fetches the news feeds now and updates their articles.",
            "cms_sync_news_feeds (with source_id for one feed)",
        ),
    ],
    "cms.pageview": [
        ("IP lookup (page view dashboard)", "Looks up where a visitor's IP address is.", None),
    ],
    "cms.sponsor": [
        (
            "Scan projects",
            "Adds sponsors and sponsor years for organizations named in current and past projects.",
            "cms_scan_project_sponsors",
        ),
    ],
    "event.checkin": [
        ("Scanner (Open Console)", "The check-in console that scans attendees' tickets.", None),
        ("Export", "Downloads the check-in's records as an Excel file.", None),
    ],
    "event.currentprojectschedule": [
        (
            "Winners display",
            "Designs, previews and opens the winners display.",
            "get_winners_display and update_winners_display (its settings and Show winners, not the preview)",
        ),
        (
            "Sync from Google Sheets / Pull",
            "Rebuilds the schedule from its Google Sheet now.",
            "preview_schedule_sync, then sync_project_schedule (full access with sheet syncs enabled)",
        ),
        ("Auto-sync settings", "Turns the schedule's automatic sync on or off and sets its interval.", None),
    ],
    "event.event": [
        (
            "Registration Google Sheet > Manage sync",
            "Connects a registration Google Sheet to the event, and previews or runs its sync.",
            "sync_registration_sheet and get_registration_sheet_status, once a sheet is connected",
        ),
        ("Copy from existing Event", "Fills a new event's form from an existing event.", "get_record + create_record"),
    ],
    "event.eventregistration": [
        ("Send All Tickets", "Emails every registrant of one event their ticket.", None),
    ],
    "mail.emailcampaign": [
        ("Send Campaign", "Previews, confirms and sends the campaign.", SEND_OVER_MCP.format(channel="email")),
        ("Preview Email / Preview Recipients", "Shows the rendered email and who it goes to.", None),
        ("Import Gmail HTML", "Replaces the campaign body with a Gmail draft's HTML.", None),
        ("Duplicate campaign", "Copies the campaign as a new draft.", "run_admin_action duplicate_campaigns_action"),
        ("Delivery monitoring", "Opens Email Monitoring for the sent campaign.", "get_campaign_status"),
    ],
    "mail.smscampaign": [
        ("Send SMS Campaign", "Previews, confirms and sends the campaign.", SEND_OVER_MCP.format(channel="sms")),
        ("Preview SMS / Preview Recipients", "Shows the rendered text and who it goes to.", None),
    ],
    # The settings models D-6 opens for reading (bridge.exposure.READ_ONLY_CONFIG_LABELS); their own pages stay here.
    "mail.smsconfig": [
        ("Short /register link and QR code", "Shows the /register QR code and downloads it as an SVG or PNG.", None),
    ],
    "projects.pastprojectssheetconfig": [
        (
            "Pull Project Resources",
            "Syncs the past projects from the Project Resources sheet now.",
            "preview_past_projects_sync, then sync_past_projects (full access with sheet syncs enabled)",
        ),
        ("Auto Sync", "Turns the past projects' automatic sync on or off and sets its interval.", None),
    ],
    "projects.semester": [
        ("Import CSV", "Imports a semester's projects from a CSV file.", None),
        ("Publish All", "Publishes every unpublished semester.", "run_admin_action publish_selected"),
    ],
}
ADMIN_ONLY_NOTE = (
    "These buttons and pages exist only in I2G Admin. Where over_mcp names a tool, it does the same (or the part it "
    "names); the others have no MCP equivalent, so ask the user to do it in I2G Admin."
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
