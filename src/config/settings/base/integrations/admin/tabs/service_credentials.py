"""Site Settings → Service Credentials: one tab group over every provider credential."""

# Every provider credential, in the order Notification Delivery lists them.
SERVICE_CREDENTIAL_MODELS = (
    "core.awscredentialconfig",
    "core.smtpproviderconfig",
    "core.microsoftgraphproviderconfig",
    "core.microsoftgraphaccesscheck",
    "core.gmailapiproviderconfig",
    "core.gmailaccessaccount",
    "core.googlecredentialconfig",
    "core.sendverificationconfig",
)

SERVICE_CREDENTIAL_TABS = [
    {
        "models": list(SERVICE_CREDENTIAL_MODELS),
        "items": [
            {"title": "AWS Credentials", "link": "/admin/core/awscredentialconfig/"},
            {"title": "SMTP", "link": "/admin/core/smtpproviderconfig/"},
            {"title": "Microsoft Graph", "link": "/admin/core/microsoftgraphproviderconfig/"},
            {"title": "Graph Access Checks", "link": "/admin/core/microsoftgraphaccesscheck/"},
            {"title": "Gmail API", "link": "/admin/core/gmailapiproviderconfig/"},
            {"title": "Gmail IMAP (Template Import)", "link": "/admin/core/gmailaccessaccount/"},
            {"title": "Google Credentials", "link": "/admin/core/googlecredentialconfig/"},
            {"title": "Send Verification", "link": "/admin/core/sendverificationconfig/"},
        ],
    },
]
