from datetime import timedelta
from urllib.parse import urlsplit

from django.test import override_settings
from django.utils import timezone

from apps.authn.models import Member
from apps.mail.models import SmsConfig, SmsLinkRevocation, SmsLinkToken

from ..workflows import EXECUTE, WorkflowTests, args

OPERATION = "mail.SmsConfig.change"


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class SmsSettingsTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.config = SmsConfig.load()
        self.config.links_enabled = True
        self.config.personal_links_enabled = True
        self.config.save()
        self.member = Member.objects.create_user(email="test-person@example.invalid")
        self.client.force_login(self.admin)

    def link(self, index):
        return SmsLinkToken.objects.create(
            purpose="login",
            token_hash=f"{index:064d}",
            member=self.member,
            epoch=self.config.personal_links_epoch,
            expires_at=timezone.now() + timedelta(days=1),
            redirect_path="/",
        )

    def proposal(self):
        arguments = args(OPERATION, pk=str(self.config.pk), values={"personal_links_enabled": False})
        response = self.ok(EXECUTE, arguments)
        self.assertEqual(response["status"], "approval_required")
        self.assertFalse(response["preview"].get("finish_in_admin"))
        return arguments, response

    def approve(self, proposal, word):
        route = urlsplit(proposal["approval_url"]).path
        self.assertEqual(self.client.post(route, {"decision": "approve", "confirmation_word": word}).status_code, 302)

    def test_revocations_need_typed_approval_and_replay_and_do_not_expose_tokens(self):
        link = self.link(1)
        arguments, proposal = self.proposal()
        self.assertEqual(proposal["preview"]["personal_links_to_revoke"], 1)
        self.assertNotIn(link.token_hash, str(proposal))
        self.approve(proposal, "approve")
        self.assertEqual(self.inspect("approval.status", approval_id=proposal["approval_id"])["status"], "pending")
        self.approve(proposal, "revoke personal links")
        link.refresh_from_db()
        self.assertIsNone(link.revoked_at)

        result = self.ok(EXECUTE, arguments)

        self.assertEqual(result["revoked_personal_links"], 1)
        link.refresh_from_db()
        self.assertIsNotNone(link.revoked_at)
        self.assertEqual(SmsLinkRevocation.objects.get().actor, self.admin)

    def test_replaced_link_at_same_count_requires_new_approval(self):
        link = self.link(2)
        arguments, proposal = self.proposal()
        self.approve(proposal, "revoke personal links")
        link.delete()
        replacement = self.link(3)

        self.assertIn("reviewed data changed", self.fails(EXECUTE, arguments))

        replacement.refresh_from_db()
        self.config.refresh_from_db()
        self.assertIsNone(replacement.revoked_at)
        self.assertTrue(self.config.personal_links_enabled)
        self.assertFalse(SmsLinkRevocation.objects.exists())
