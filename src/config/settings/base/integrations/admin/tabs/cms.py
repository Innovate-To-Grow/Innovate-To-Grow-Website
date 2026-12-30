"""Content Management System: the News Management tabs and the Page Content tabs."""

CMS_TABS = [
    {
        "models": ["cms.newsarticle", "cms.newsfeedsource", "cms.newssynclog"],
        "items": [
            {"title": "Articles", "link": "/admin/cms/newsarticle/"},
            {"title": "Feed Sources", "link": "/admin/cms/newsfeedsource/"},
            {"title": "Sync Logs", "link": "/admin/cms/newssynclog/"},
        ],
    },
    {
        "models": [
            "cms.sitesettings",
            "cms.cmspage",
            "cms.apppagecontent",
            "cms.cmsasset",
            "cms.sponsor",
            "cms.eventarchive",
            "cms.cmsembedwidget",
            "cms.cmsembedallowedhost",
            "cms.menu",
            "cms.headerlink",
            "cms.footercontent",
            "cms.customcssrevision",
        ],
        "items": [
            {"title": "Site Settings", "link": "/admin/cms/sitesettings/"},
            {"title": "Pages", "link": "/admin/cms/cmspage/"},
            {"title": "App Pages", "link": "/admin/cms/apppagecontent/"},
            {"title": "Assets", "link": "/admin/cms/cmsasset/"},
            {"title": "Sponsors", "link": "/admin/cms/sponsor/"},
            {"title": "Event Archives", "link": "/admin/cms/eventarchive/"},
            {"title": "Embed Widgets", "link": "/admin/cms/cmsembedwidget/"},
            {"title": "Embed Allowed Hosts", "link": "/admin/cms/cmsembedallowedhost/"},
            {"title": "Menus", "link": "/admin/cms/menu/"},
            {"title": "Header Links", "link": "/admin/cms/headerlink/"},
            {"title": "Footer", "link": "/admin/cms/footercontent/"},
            # Earlier versions of the site's custom CSS: rarely opened, so it is the last tab, where Unfold's
            # "···" overflow collects it first on a narrow screen.
            {"title": "CSS History", "link": "/admin/cms/customcssrevision/"},
        ],
    },
]
