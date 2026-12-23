"""Events: the Events & Registrations tabs and the Current Projects & Schedule tabs."""

EVENT_TABS = [
    {
        "models": [
            "event.event",
            "event.eventregistration",
            "event.checkin",
            "event.checkinrecord",
            "event.registrationsheetsynclog",
        ],
        "items": [
            {"title": "Events", "link": "/admin/event/event/"},
            {"title": "Registrations", "link": "/admin/event/eventregistration/"},
            {"title": "Check-ins", "link": "/admin/event/checkin/"},
            {"title": "Check-in Records", "link": "/admin/event/checkinrecord/"},
            {"title": "Registration Sync Logs", "link": "/admin/event/registrationsheetsynclog/"},
        ],
    },
    {
        "models": [
            "event.currentprojectschedule",
            "event.currentproject",
            "event.schedulesynclog",
        ],
        "items": [
            {"title": "Current Projects & Schedule", "link": "/admin/event/currentprojectschedule/"},
            {"title": "Current Projects (synced)", "link": "/admin/event/currentproject/"},
            {"title": "Schedule Sync Logs", "link": "/admin/event/schedulesynclog/"},
        ],
    },
]
