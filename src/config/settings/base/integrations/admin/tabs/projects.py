"""Projects: the Projects tabs and the Project Resources tabs."""

PROJECT_TABS = [
    {
        "models": ["projects.project", "projects.semester"],
        "items": [
            {"title": "Projects", "link": "/admin/projects/project/"},
            {"title": "Semesters", "link": "/admin/projects/semester/"},
        ],
    },
    {
        "models": [
            "projects.pastprojectssheetconfig",
            "projects.pastprojectshare",
            "projects.pastprojectsynclog",
        ],
        "items": [
            {"title": "Project Resources", "link": "/admin/projects/pastprojectssheetconfig/"},
            {"title": "Shared Links", "link": "/admin/projects/pastprojectshare/"},
            {"title": "Project Resource Sync Logs", "link": "/admin/projects/pastprojectsynclog/"},
        ],
    },
]
