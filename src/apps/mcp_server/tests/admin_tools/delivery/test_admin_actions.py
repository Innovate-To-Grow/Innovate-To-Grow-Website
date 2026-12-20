from uuid import uuid4

from django.test import override_settings

from apps.mail.models import EmailCampaign, SmsCampaign
from apps.mcp_server.tests.helpers import McpTestClient, make_connection, make_token

from .support import DeliveryCase

RESUME = "resume_paused_recipients_action"
MODELS = (("mail.EmailCampaign", EmailCampaign), ("mail.SmsCampaign", SmsCampaign))


class DeliveryActionTests(DeliveryCase):
    """Admin actions that deliver messages follow the same opt-in as the send tools."""

    def setUp(self):
        super().setUp()
        self.email = EmailCampaign.objects.create(subject="I2G", body="Hi", audience_type="manual")
        self.sms = SmsCampaign.objects.create(name="I2G", message="Hi", audience_type="manual")
        self.pks = {EmailCampaign: str(self.email.pk), SmsCampaign: str(self.sms.pk)}

    def _check(self, client, *, offered):
        for label, model in MODELS:
            with self.subTest(model=label):
                described = str(client.call_json("describe_model", {"model": label})[0])
                self.assertEqual(RESUME in described, offered)
                data, is_error = client.call_json(
                    "run_admin_action", {"model": label, "action": RESUME, "pks": [self.pks[model]]}
                )
                if offered:
                    self.assertFalse(is_error, data)
                    self.assertEqual(data["status"], "approval_required")
                else:
                    self.assertTrue(is_error)
                    self.assertIn("No admin action", data)

    def test_full_access_without_the_opt_in_cannot_resume_deliveries(self):
        client = McpTestClient(make_token(make_connection(self.admin, access_level="full")))
        self._check(client, offered=False)

    def test_the_opt_in_offers_resume_behind_an_admin_approval(self):
        self._check(self.mcp, offered=True)

    @override_settings(BACKGROUND_JOBS_ENABLED=False)
    def test_resume_is_hidden_when_it_would_send_from_the_web_process(self):
        self._check(self.mcp, offered=False)


class InlineSenderActionTests(DeliveryCase):
    def test_inline_senders_sheet_rewrites_and_edge_pushes_are_never_offered_even_with_the_opt_in(self):
        for label, action in (
            ("event.EventRegistration", "resend_ticket_email"),
            ("authn.Member", "sync_all_members_to_sheet"),
            ("cms.RouteRedirect", "retry_edge_sync"),
        ):
            with self.subTest(action=action):
                model = {"model": label}
                self.assertNotIn(action, str(self.ok("describe_model", model)))
                message = self.fails("run_admin_action", {**model, "action": action, "pks": [str(uuid4())]})
                self.assertIn("No admin action", message)
