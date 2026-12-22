"""Dynamic Forms in the admin: one sidebar entry (CMS section) and one tab group across its lists.

The tabs show on the lists only; a form's own page is the builder, which has its own tabs. The sidebar entry is
highlighted on every Dynamic Forms page (lists, builder, responses, exports, audit log and the pages in between).
"""

DYNAMIC_FORMS_PATH = "/admin/dynamic_forms/"
FORMS_LINK = f"{DYNAMIC_FORMS_PATH}dynamicform/"


def is_dynamic_forms(request):
    return request.path.startswith(DYNAMIC_FORMS_PATH)


DYNAMIC_FORMS_TABS = [
    {
        "models": [
            "dynamic_forms.dynamicform",
            "dynamic_forms.dynamicformresponse",
            "dynamic_forms.dynamicformexport",
            "dynamic_forms.dynamicformauditevent",
        ],
        "items": [
            {"title": "Forms", "link": FORMS_LINK},
            {"title": "Responses", "link": f"{DYNAMIC_FORMS_PATH}dynamicformresponse/"},
            {"title": "Exports", "link": f"{DYNAMIC_FORMS_PATH}dynamicformexport/"},
            {"title": "Audit Log", "link": f"{DYNAMIC_FORMS_PATH}dynamicformauditevent/"},
        ],
    },
]
