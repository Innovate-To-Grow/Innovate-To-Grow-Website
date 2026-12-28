"""Exceptional paths: dedicated tools and session-only handoffs. Every entry has a specific reason and next step."""

from ...tools.admin.bridge.exposure import PRIVATE_LOGS

# Operation ids for custom URLs come from register_operation(routes=...). The remaining built-in MCP tools are here.
ROUTES = {
    "event_currentprojectschedule_winners_display": "get_winners_display, update_winners_display",
    "event_currentprojectschedule_open_winners_display": "get_winners_display",
    "cms_sponsor_scan": "cms_scan_project_sponsors",
    "cms_newsfeedsource_sync_all_feeds": "cms_sync_news_feeds",
    "cms_newsfeedsource_sync_this_feed": "cms_sync_news_feeds",
    "cms_cmspage_route_conflict": "cms_check_route",
    "index": "list_models",
    "app_list": "list_models",
    "search": "search_records",
    "autocomplete": "search_records",
    "cms_cmspage_assets": "search_records",
    "cms_cmspage_asset_upload": "cms_upload_asset",
    "authn_member_profile_image": "update_record",
    "reg-member-info": "find_members",
    "reg-event-info": "get_record",
    "projects_pastprojectssheetconfig_pull": "sync_past_projects",
    "event_currentprojectschedule_pull": "sync_project_schedule",
    "event_currentprojectschedule_sync_from_google_sheets": "sync_project_schedule",
    "event_currentprojectschedule_sync_from_google_sheets_detail": "sync_project_schedule",
    "mail_emailcampaign_delivery_monitoring_action": "get_campaign_status",
}
for channel, button in (("email", "send_campaign_action"), ("sms", "send_sms_campaign_action")):
    prefix = f"mail_{channel}campaign_"
    for suffix in ("send_confirm", button):
        ROUTES[prefix + suffix] = f"send_{channel}_campaign"
    for suffix in ("send_status", "send_status_json"):
        ROUTES[prefix + suffix] = "get_campaign_status"

ACTIONS = {
    ("authn.Member", "sync_all_members_to_sheet"): "sync_member_sheet",
    ("event.Event", "sync_registrations_to_sheet"): "sync_registration_sheet",
}

# A continuation never asks the client to POST a URL or provide a secret.
HANDOFFS = {
    "uncertain-ticket": "Review uncertain ticket delivery in Admin → Background jobs before deciding on a retry. A lost claim may already have delivered the message.",
    "assistant-logs": "Conversation and message logs are private to the signed-in Admin. Open the corresponding log list in System Intelligence. Do not copy prompts or replies into MCP.",
    "private-search": "The search would query protected credentials, session data, file paths or private notes. Open the model list in the signed-in Admin and use its search box. Resume with the visible row ID.",
    "roles": "Use the Account type filter in Admin → Members. To grant or remove Admin access, use member.access with the selected member ID, have the connection owner approve it in Admin, and repeat the MCP call. To deactivate or delete an active Admin, open that account in Members and follow the lockout checks.",
    "identity": "Requires the user's sign-in session. Open the named Admin page and complete the login, verification or password challenge there.",
    "credentials": "Secret provisioning requires a credential custodian. Open the provider in Admin, install or rotate the material there and return to its metadata view.",
    "control": "Use the protected records view for status metadata. Only a signed-in person can review private arguments, decide approvals, roll back calls or revoke grants in MCP Connections.",
    "session": "Requires an interactive browser session. Sign in and follow this Admin link. No session is shared with MCP.",
    "attachment": "Private or quarantined bytes need the authenticated download checks. Open the selected record and choose its file in Admin.",
    "assets": "This is a browser asset. Open the Admin page in the browser to render or download it.",
    "workbook": "A password-bearing workbook must be staged in Admin. Choose Members → Import Excel. Resume a saved batch with its ID.",
    "oauth": "Requires browser OAuth consent. Open MCP Connections → Connect an AI client and select the scope of the new connection.",
}
HUMAN_MODELS = {
    **dict.fromkeys(PRIVATE_LOGS, "assistant-logs"),
    **{
        f"core.{name}": "credentials"
        for name in (
            "AWSCredentialConfig",
            "GmailAccessAccount",
            "GmailApiProviderConfig",
            "GoogleCredentialConfig",
            "MicrosoftGraphProviderConfig",
            "SMTPProviderConfig",
            "SendVerificationConfig",
        )
    },
    "system_intelligence.LLMProviderConfig": "credentials",
    **{f"mcp_server.Mcp{name}": "control" for name in ("Connection", "CallLog", "Approval")},
}
HUMAN_ROUTES = {
    "admin-login": "identity",
    "admin-send-verification-challenge": "identity",
    "login": "identity",
    "logout": "identity",
    "password_change": "identity",
    "password_change_done": "identity",
    "auth_user_password_change": "identity",
    "authn_contactphone_verify_by_code": "identity",
    "authn_member_impersonate": "session",
    "jsi18n": "assets",
    "view_on_site": "session",
    "core_legacy_view_launch": "session",
    "mcp_server_connect": "oauth",
    "mcp_server_mcpconnection_connect_client": "oauth",
    "mcp_server_mcpconnection_revoke_connection": "control",
    "mcp_server_mcpcalllog_roll_back_call": "control",
    "mcp_server_mcpapproval_decide": "control",
    "mcp_server_download": "attachment",
    "helpdesk_ticket_attachment": "attachment",
    **{f"core_gmailapiproviderconfig_{name}_key": "credentials" for name in ("install", "remove")},
    **{
        f"core_microsoftgraphproviderconfig_{name}": "credentials"
        for name in ("install_certificate", "remove_certificates", "rollback_certificate", "download_certificate")
    },
    **{f"system_intelligence_llmproviderconfig_{name}_key_action": "credentials" for name in ("install", "remove")},
}
HUMAN_ACTIONS = {
    ("mcp_server.McpCallLog", "roll_back_selected"): "control",
    ("mcp_server.McpConnection", "revoke_selected"): "control",
}
BUTTONS = {
    ("helpdesk.Ticket", "move_to_queue_here"): "helpdesk.Ticket.move_to_queue",
    ("event.EventRegistration", "_send_ticket_email"): "tickets.save_and_send",
    ("event.Event", "copy_from"): "event.copy_template",
}
