"""Members & Authentication: the Emails & Phones tabs and the Members tabs."""

AUTHN_TABS = [
    {
        "models": ["authn.contactemail", "authn.contactphone"],
        "items": [
            {"title": "Emails", "link": "/admin/authn/contactemail/"},
            {"title": "Phones", "link": "/admin/authn/contactphone/"},
        ],
    },
    {
        "models": [
            "authn.member",
            "authn.membersheetsyncconfig",
            "authn.membersheetsynclog",
            "authn.memberimportbatch",
        ],
        "items": [
            {"title": "Members", "link": "/admin/authn/member/"},
            {"title": "Member Sheet Sync", "link": "/admin/authn/membersheetsyncconfig/"},
            {"title": "Sync Logs", "link": "/admin/authn/membersheetsynclog/"},
            {"title": "Member Imports", "link": "/admin/authn/memberimportbatch/"},
        ],
    },
]
