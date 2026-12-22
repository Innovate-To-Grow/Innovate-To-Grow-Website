"""D-6: four settings models the "config" name rule hides hold no secret. MCP reads them, with secret-looking fields
still hidden, and never writes them: they choose where outbound syncs write and how sign-in codes are sent."""

import json

from apps.authn.models import MemberSheetSyncConfig
from apps.core.models import SendVerificationConfig
from apps.mail.models import SmsConfig
from apps.projects.models import PastProjectsSheetConfig

from ..support import AdminToolTestCase

SECRET = "never-shown-signing-secret"
READ_ONLY = "is read-only over MCP; change it in I2G Admin"


class ConfigAllowlistTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.records = {
            "mail.SmsConfig": SmsConfig.load(),
            "projects.PastProjectsSheetConfig": PastProjectsSheetConfig.objects.create(
                name="Archive", sheet_id="sheet-archive", worksheet_name="Projects", is_active=True
            ),
            "authn.MemberSheetSyncConfig": MemberSheetSyncConfig.objects.create(
                is_enabled=True, google_sheet_id="sheet-members"
            ),
            "core.SendVerificationConfig": SendVerificationConfig.objects.create(
                name="Production", is_active=True, hmac_secret=SECRET, hmac_key_secret=SECRET, sms_daily_limit=300
            ),
        }

    def get(self, label):
        return self.ok("get_record", {"model": label, "pk": str(self.records[label].pk)})

    def test_they_are_listed_read_only(self):
        listed = {entry["model"]: entry["permissions"] for entry in self.ok("list_models", {})["models"]}
        for label in self.records:
            with self.subTest(label):
                self.assertIn(label, listed)
                self.assertTrue(listed[label]["view"])
                self.assertFalse(listed[label]["can_write"])

    def test_an_agent_can_check_the_settings_before_it_acts(self):
        sms = self.get("mail.SmsConfig")["record"]
        self.assertEqual((sms["quiet_hours_start"], sms["quiet_hours_end"]), ("20:00:00", "09:00:00"))
        self.assertIn("links_enabled", sms)
        self.assertTrue(self.get("authn.MemberSheetSyncConfig")["record"]["is_enabled"])
        found = self.ok("search_records", {"model": "projects.PastProjectsSheetConfig", "query": "archive"})
        self.assertEqual((found["count"], found["results"][0]["pk"]), (1, str(self.records[found["model"]].pk)))

    def test_secret_fields_stay_hidden(self):
        record = self.get("core.SendVerificationConfig")
        described = self.ok("describe_model", {"model": "core.SendVerificationConfig"})

        self.assertEqual(record["record"]["sms_daily_limit"], 300)
        self.assertNotIn(SECRET, json.dumps(record))
        self.assertFalse([name for name in record["record"] if "secret" in name])
        names = [field["name"] for field in described["fields"]] + list(described["record_fields"])
        self.assertFalse([name for name in names if "secret" in name])

    def test_every_write_is_refused_before_the_admin_is_asked(self):
        for label, record in self.records.items():
            pk = str(record.pk)
            calls = {
                "update_record": {"model": label, "pk": pk, "values": {"auto_sync_enabled": True}},
                "create_record": {"model": label, "values": {}},
                "delete_record": {"model": label, "pk": pk},
                "run_admin_action": {"model": label, "action": "export_data", "pks": [pk]},
            }
            for tool, arguments in calls.items():
                with self.subTest(label=label, tool=tool):
                    self.assertIn(READ_ONLY, self.fails(tool, arguments))
        self.assertEqual(SendVerificationConfig.objects.get().hmac_secret, SECRET)
