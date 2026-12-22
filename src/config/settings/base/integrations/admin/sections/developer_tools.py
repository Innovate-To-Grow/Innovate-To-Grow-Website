"""Developer Tools in the admin: the tab group of its Token Blacklist entry.

The sidebar section lists Background Jobs, Encryption Keys and Token Blacklist (``layout.navigation``). The first two
are single pages with no tab row. The two token pages are SimpleJWT's own admin models: they share one row, and the
sidebar entry is its first tab, so it stays highlighted on both.
"""

DEVELOPER_TOOLS_TABS = [
    {
        "models": ["token_blacklist.outstandingtoken", "token_blacklist.blacklistedtoken"],
        "items": [
            {"title": "Outstanding Tokens", "link": "/admin/token_blacklist/outstandingtoken/"},
            {"title": "Blacklisted Tokens", "link": "/admin/token_blacklist/blacklistedtoken/"},
        ],
    },
]
