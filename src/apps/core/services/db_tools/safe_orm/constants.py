import re

SENSITIVE_FIELD_RE = re.compile(
    r"(password|secret|token|api[_-]?key|private|credential|session|hash|salt)",
    re.IGNORECASE,
)
# is_staff makes a member an Admin with every permission (is_superuser only mirrors it), so neither is ever read or
# written through the assistant: account elevation stays in the Members admin.
DENIED_FIELD_NAMES = {
    "is_staff",
    "is_superuser",
    "groups",
    "user_permissions",
    "permissions",
    "bypass_password",
}
# Dynamic forms as a whole: respondents' answers and files, private exports, per-form access grants and their audit
# trail. They are reachable only through CMS → Dynamic Forms, which checks each form's grants (apps/dynamic_forms/
# access.py); the app label also covers every model the app adds later and Django's tables for them.
DENIED_READ_APP_LABELS = {"admin", "contenttypes", "sessions", "dynamic_forms"}
DENIED_WRITE_APP_LABELS = DENIED_READ_APP_LABELS | {"auth"}
DENIED_MODEL_LABELS = {
    "auth.group",
    "auth.permission",
    # Step-up grants: a short-lived proof that a member just passed an identity check, which authorizes a verified
    # profile update. A written or read grant row would let a caller skip that check. Its name matches no name part.
    "authn.accountstepupgrant",
    # Staged member imports: sheet values, member snapshots and the admin's pending choices, written only by the
    # Members → Import review and purged on a schedule. None of their names matches DENIED_MODEL_NAME_PARTS.
    "authn.memberimportbatch",
    "authn.memberimportrow",
    "core.awscredentialconfig",
    # The MCP server's grants and their trail. A written connection, authorization request or code would hand an AI
    # client an Admin's access (or widen it); tokens are bearer secrets (stored hashed, but a written hash is a known
    # token); a written approval would let a client run a destructive call no Admin approved; the call log and changes
    # are the audit trail of every MCP write, and a change's before/after snapshots hold full rows (any field of any
    # model a tool touched). Staff read them in MCP Server.
    # Only some names match DENIED_MODEL_NAME_PARTS ("token"), so every model is listed.
    "mcp_server.mcpaccesstoken",
    "mcp_server.mcpapproval",
    "mcp_server.mcpauthorizationcode",
    "mcp_server.mcpauthorizationrequest",
    "mcp_server.mcpcalllog",
    "mcp_server.mcpchange",
    "mcp_server.mcpconnection",
    "mcp_server.mcpjoblink",
    "mcp_server.mcprefreshtoken",
    # Delivery-rate policy, live pacing state and usage: changing them would let a caller raise a rate or reopen a
    # provider breaker outside Mail → Delivery Rates. None of their names matches DENIED_MODEL_NAME_PARTS.
    "core.deliveryratelimit",
    "core.deliveryratepolicy",
    "core.deliveryratestate",
    "core.deliveryusagebucket",
    "core.emailserviceconfig",
    # Email telemetry, bounce processing and the Message Trace sync: written only by the delivery facade, the bounce
    # processor and the trace sync. A write would falsify the delivery record or move the bounce scan's checkpoint or
    # the trace sync's backoff; staff read them on the Email Monitoring dashboard. None of their names matches
    # DENIED_MODEL_NAME_PARTS.
    "core.emailbounce",
    "core.emaildeliverytracestate",
    "core.emailmonitorstate",
    "core.outboundemail",
    "core.outboundemailattempt",
    # The inbound mail queue (metadata of every message the helpdesk's intake lists) and the helpdesk built on it:
    # mail content, the people who wrote it, staff decisions on it, and the intake's checkpoint and lease (a write
    # would skip or re-import mail). Staff work them in Helpdesk.
    "core.inboundmessage",
    "helpdesk.assignmentgroup",
    "helpdesk.helpdesksettings",
    "helpdesk.ingestrecord",
    "helpdesk.intakestate",
    "helpdesk.responsetemplate",
    "helpdesk.slatarget",
    "helpdesk.ticket",
    "helpdesk.ticketattachment",
    "helpdesk.ticketcategory",
    "helpdesk.ticketevent",
    "helpdesk.ticketmessage",
    # Request limits: changing a policy, a Smart factor or the process heartbeats would loosen or tighten every
    # caller's limits outside the admin's audited page. None of their names matches DENIED_MODEL_NAME_PARTS.
    "core.requestlimitprocess",
    "core.requestratelimitpolicy",
    "core.requestratelimitstate",
    "core.gmailaccessaccount",
    # The Gmail API service account and its impersonation allow-list (the subject list matches no name part).
    "core.gmailapiproviderconfig",
    "core.gmailapisubject",
    "core.googlecredentialconfig",
    "core.microsoftgraphaccesscheck",
    "core.microsoftgraphcertificate",
    "core.microsoftgraphmailboxscope",
    "core.microsoftgraphpermissioncheck",
    "core.microsoftgraphproviderconfig",
    # Bounced addresses: staff review decisions, the bulk-mail suppression list and their audit log, written only by
    # Mail → Email Monitoring → Bounced addresses (a write would lift or set a suppression outside its guards).
    "mail.bounceaggregationstate",
    "mail.bouncedaddress",
    "mail.bouncedaddressaction",
    "mail.bouncedaddresscampaign",
    # The universal inbox's per-account state: summaries of the newest messages of every inbox account (senders,
    # subjects, previews), written only by the inbox poller and the inbox's reads. Staff read them in Mail -> Inbox.
    "mail.inboxaccountstate",
    # SMS policy: the opt-out list (a write would text a number that replied STOP, or stop texting one), its sync
    # state, the ticket-text log and the audit of personal sign-in link revocations, written only by Mail → SMS
    # Settings / SMS Opt-outs and the senders. SMS links and SMS settings match "token" / "config" in
    # DENIED_MODEL_NAME_PARTS.
    "mail.smslinkrevocation",
    "mail.smsoptout",
    "mail.smsoptoutsyncstate",
    "mail.ticketsms",
    "system_intelligence.systemintelligenceconfig",
    "cms.cmsblock",
    "cms.cmspage",
}
DENIED_MODEL_NAME_PARTS = ("credential", "config", "permission", "session", "logentry", "token")
# Readable, never written by a proposed record write (nor are Django's auto-created many-to-many tables, such as
# Member.groups: see ``is_model_denied``). Contact rows are sign-in factors: a verified address or number signs in to
# its account, so they change only in the Members admin, under its owner guards and #732's code-only rule for phones.
# Verification challenges are the proof of a one-time code: a pending admin sign-in code re-pointed to another member
# signs in as them, and a phone challenge set to "verified" is a grant that event registration accepts. Accepting an
# admin invitation makes its address's member an Admin (is_staff is full power), so invitations are written only in
# the admin. The active RSA and hybrid key pairs decrypt password sign-ins. Replacing a public key breaks sign-in
# until a new key pair is made.
# Background jobs run whatever kind and payload a row names (a notification email to any address, a resent campaign
# or ticket), and retries go through the admin's Retry action and its guards; nothing in the assistant queues a job.
# The admin keeps the keys and the jobs read-only too.
DENIED_WRITE_MODEL_LABELS = frozenset(
    {
        "authn.admininvitation",
        "authn.contactemail",
        "authn.contactphone",
        "authn.emailauthchallenge",
        "authn.hybridkemkeypair",
        "authn.phoneverificationchallenge",
        "authn.rsakeypair",
        "core.backgroundjob",
    }
)
SAFE_LOOKUPS = frozenset(
    {
        "exact",
        "iexact",
        "contains",
        "icontains",
        "in",
        "gt",
        "gte",
        "lt",
        "lte",
        "startswith",
        "istartswith",
        "endswith",
        "iendswith",
        "range",
        "date",
        "year",
        "month",
        "day",
        "isnull",
    }
)

__all__ = [
    "DENIED_FIELD_NAMES",
    "DENIED_MODEL_LABELS",
    "DENIED_MODEL_NAME_PARTS",
    "DENIED_READ_APP_LABELS",
    "DENIED_WRITE_APP_LABELS",
    "DENIED_WRITE_MODEL_LABELS",
    "SAFE_LOOKUPS",
    "SENSITIVE_FIELD_RE",
]

# Most rows any record listing (an assistant tool) returns in one call.
MAX_ROWS = 50
