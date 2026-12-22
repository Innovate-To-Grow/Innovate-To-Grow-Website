"""System Intelligence in the admin: its sidebar section and its Usage & Logs tab group.

The sidebar lists AI Providers (``LLMProviderConfig``), Assistant Settings (``SystemIntelligenceConfig``) and Usage &
Logs. Usage & Logs opens the usage dashboard (a custom page); its tabs also hold the conversation logs and the message
logs of the public assistant and past-project AI search, and its sidebar entry stays highlighted on all of them.
The sidebar shows at most one entry per tab group, so the two configuration pages are separate entries, not tabs.
"""

from apps.core.utils.access import user_can_access_app

USAGE_PATH = "/admin/system-intelligence/usage/"
SETTINGS_PATH = "/admin/system_intelligence/systemintelligenceconfig/"
PROVIDERS_PATH = "/admin/system_intelligence/llmproviderconfig/"
CONVERSATION_LOGS_PATH = "/admin/system_intelligence/assistantconversationlog/"
MESSAGE_LOGS_PATH = "/admin/system_intelligence/assistantmessagelog/"
USAGE_PAGE = "system_intelligence_usage"

_USAGE_GROUP_PATHS = (USAGE_PATH, CONVERSATION_LOGS_PATH, MESSAGE_LOGS_PATH)

USAGE_TABS = [
    {"title": "Usage Dashboard", "link": USAGE_PATH},
    {"title": "Conversation Logs", "link": CONVERSATION_LOGS_PATH},
    {"title": "Message Logs", "link": MESSAGE_LOGS_PATH},
]

SYSTEM_INTELLIGENCE_TABS = [
    {
        "models": [
            "system_intelligence.assistantconversationlog",
            "system_intelligence.assistantmessagelog",
        ],
        "items": USAGE_TABS,
    },
    {"page": USAGE_PAGE, "items": USAGE_TABS},
]


def _can_use(request):
    return user_can_access_app(request.user, "system_intelligence")


def is_usage_group(request):
    return request.path.startswith(_USAGE_GROUP_PATHS)


SYSTEM_INTELLIGENCE_SECTION = {
    "title": "System Intelligence",
    "permission": _can_use,
    "items": [
        {"title": "AI Providers", "link": PROVIDERS_PATH, "permission": _can_use},
        {"title": "Assistant Settings", "link": SETTINGS_PATH, "permission": _can_use},
        {"title": "Usage & Logs", "link": USAGE_PATH, "permission": _can_use, "active": is_usage_group},
    ],
}
