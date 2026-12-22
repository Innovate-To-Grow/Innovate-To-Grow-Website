"""Guard for ``catalog/admin_only.py`` (F-12): every custom admin URL of a model the generic tools reach is pinned here,
so a new button or page fails this test until someone describes it in ``ADMIN_ONLY`` (or marks it internal below)."""

from django.contrib import admin
from django.test import SimpleTestCase

from apps.mcp_server.services.tools.admin.bridge.exposure import is_exposed
from apps.mcp_server.services.tools.admin.catalog.admin_only import ADMIN_ONLY

# Django's own change-form URLs and the project's confirmation steps, which every admin has.
FRAMEWORK = ("_changelist", "_add", "_history", "_delete", "_change", "_confirm_action", "_confirm_change")
# Each model's custom URL names, without their "<app>_<model>_" prefix.
KNOWN = {
    "authn.contactphone": {"normalize_preview", "normalize_apply", "verify_by_code"},
    "authn.member": {
        *("import_excel", "import_review", "import_confirm", "import_discard", "import_result", "import_template"),
        *("export_excel", "impersonate", "profile_image", "switch_primary_email"),
    },
    "cms.cmsembedwidget": {"page_blocks", "page_info", "app_routes"},
    "cms.newsfeedsource": {"sync_all_feeds", "sync_this_feed"},
    "cms.pageview": {"ip_geo_lookup"},
    "cms.routeredirect": {"conflict_check"},
    "cms.sponsor": {"scan"},
    "event.checkin": {"scanner", "export"},
    "event.currentprojectschedule": {
        *("winners_display", "winners_display_preview", "open_winners_display", "pull", "save_sync_settings"),
        *("sync_from_google_sheets", "sync_from_google_sheets_detail"),
    },
    "event.event": {"sheet_sync", "sheet_sync_preview"},
    "event.eventregistration": {"send_all_ticket_emails", "reg-member-info", "reg-event-info"},
    "mail.emailcampaign": {
        *("inline_preview", "import_gmail_html", "import_gmail_html_confirm", "import_gmail_html_action"),
        *("preview_recipients", "preview_recipients_action", "preview_email_action", "duplicate_campaign_action"),
        *("send_preview", "send_confirm", "send_status", "send_status_json", "send_campaign_action"),
        "delivery_monitoring_action",
    },
    "mail.smscampaign": {
        *("preview_recipients", "preview_recipients_action", "preview_sms_action"),
        *("send_preview", "send_confirm", "send_status", "send_status_json", "send_sms_campaign_action"),
    },
    # Readable since D-6 (bridge.exposure.READ_ONLY_CONFIG_LABELS).
    "mail.smsconfig": {"register_qr"},
    "projects.pastprojectssheetconfig": {"pull", "save_sync_settings"},
    "projects.semester": {"projects_publish_all", "projects_import_csv"},
}
# Endpoints the admin's own pages call (JSON for a form widget, an image): no button or page of their own.
INTERNAL = {
    "authn.member": {"profile_image"},
    "cms.cmsembedwidget": {"page_blocks", "page_info", "app_routes"},
    "cms.routeredirect": {"conflict_check"},
    "event.eventregistration": {"reg-member-info", "reg-event-info"},
    "mail.emailcampaign": {"inline_preview"},
}


def custom_urls() -> dict[str, set[str]]:
    found = {}
    for model, model_admin in admin.site._registry.items():
        if not is_exposed(model):
            continue
        opts = model._meta
        prefix = f"{opts.app_label}_{opts.model_name}_"
        names = {
            pattern.name.removeprefix(prefix)
            for pattern in model_admin.get_urls()
            if getattr(pattern, "name", None) and not pattern.name.endswith(FRAMEWORK)
        }
        if names:
            found[opts.label_lower] = names
    return found


class AdminOnlyGuardTests(SimpleTestCase):
    def test_every_custom_admin_url_is_pinned(self):
        self.assertEqual(
            custom_urls(), KNOWN, "Describe the new admin button or page in catalog/admin_only.py, then pin it here."
        )

    def test_every_model_with_a_page_people_use_is_described(self):
        for label, names in KNOWN.items():
            with self.subTest(model=label):
                if names - INTERNAL.get(label, set()):
                    self.assertIn(label, ADMIN_ONLY)
                else:
                    self.assertNotIn(label, ADMIN_ONLY)

    def test_entries_name_models_the_tools_reach_and_say_what_they_do(self):
        exposed = {model._meta.label_lower for model in admin.site._registry if is_exposed(model)}
        self.assertLessEqual(set(ADMIN_ONLY), exposed)
        for label, features in ADMIN_ONLY.items():
            for name, does, over_mcp in features:
                with self.subTest(model=label, feature=name):
                    self.assertTrue(does.endswith("."), does)
                    self.assertTrue(over_mcp is None or over_mcp.strip())
