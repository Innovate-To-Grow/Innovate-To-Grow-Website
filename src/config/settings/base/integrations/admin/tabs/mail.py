"""Broadcast Delivery: the Broadcast Campaigns tabs (email and SMS) and the Delivery Operations tabs."""

_DELIVERY_RATES_PATH = "/admin/mail/settings/rates/"


def _is_notification_delivery(request):
    # Unfold marks a tab active when its link is a prefix of the path, and Delivery Rates lives under
    # /admin/mail/settings/: without this both tabs would be highlighted there.
    return request.path.startswith("/admin/mail/settings/") and not request.path.startswith(_DELIVERY_RATES_PATH)


MAIL_TABS = [
    {
        "models": [
            "mail.emailcampaign",
            "mail.recipientlog",
            "mail.loginlinktoken",
            "mail.smscampaign",
            "mail.smsrecipientlog",
            "mail.smsoptout",
            "mail.smslinktoken",
            "mail.smslinkrevocation",
            "mail.ticketsms",
            "mail.smsconfig",
        ],
        "items": [
            {"title": "Broadcast Email", "link": "/admin/mail/emailcampaign/"},
            {"title": "Email Log", "link": "/admin/mail/recipientlog/"},
            {"title": "Login Links", "link": "/admin/mail/loginlinktoken/"},
            {"title": "Broadcast SMS", "link": "/admin/mail/smscampaign/"},
            {"title": "SMS Log", "link": "/admin/mail/smsrecipientlog/"},
            {"title": "SMS Opt-outs", "link": "/admin/mail/smsoptout/"},
            {"title": "SMS Links", "link": "/admin/mail/smslinktoken/"},
            {"title": "Ticket SMS", "link": "/admin/mail/ticketsms/"},
            {"title": "SMS Settings", "link": "/admin/mail/smsconfig/"},
            # Last on purpose: Unfold moves the last tabs of a full row behind "···" (at 1440 px that is one), and
            # an audit trail is the one to tuck away, not SMS Settings.
            {"title": "Link Revocations", "link": "/admin/mail/smslinkrevocation/"},
        ],
    },
    {
        # Email Monitoring holds every delivery figure: its tabs are Overview, Email log, Bounce reports, Bounced
        # addresses and Amazon SES (the former Delivery Dashboard, whose old address redirects there). Unfold marks
        # this tab active on every page under its link.
        "page": "mail_delivery_operations",
        "items": [
            {"title": "Email Monitoring", "link": "/admin/mail/email-monitoring/"},
            {"title": "Notification Delivery", "link": "/admin/mail/settings/", "active": _is_notification_delivery},
            {"title": "Delivery Rates", "link": _DELIVERY_RATES_PATH},
        ],
    },
]
