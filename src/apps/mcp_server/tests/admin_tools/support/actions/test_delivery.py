from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone

from apps.authn.models import AdminInvitation
from apps.core.models import BackgroundJob
from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket
from apps.mail.models import EmailCampaign, LoginLinkToken, RecipientLog, SmsCampaign, SmsLinkToken, SmsRecipientLog
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.tests.helpers import decide

from .browser import ActionCase, selection


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class DeliveryActionCase(ActionCase):
    def test_resuming_a_new_set_requires_new_review_even_when_count_is_the_same(self):
        email = EmailCampaign.objects.create(subject="Hello", body="Body", audience_type="manual", status="partial")
        sms = SmsCampaign.objects.create(name="Hi", message="Hello", audience_type="manual", status="partial")
        for campaign, log, field, before, after in [
            (email, RecipientLog, "email_address", "old@example.com", "new@example.com"),
            (sms, SmsRecipientLog, "phone_number", "+12025550110", "+12025550111"),
        ]:
            with self.subTest(channel=field):
                row = log.objects.create(campaign=campaign, status="paused", **{field: before})
                action = "resume_paused_recipients_action"
                tool, params = selection(action, campaign)
                total = BackgroundJob.objects.count()
                response = self.ok(tool, params)
                self.assertEqual(response["preview"]["impact"], {"paused_recipients": 1})
                decide(response, self.admin)
                log.objects.filter(pk=row.pk).update(**{field: after})
                self.assertIn("changed", self.fails(tool, params))
                self.assertEqual(BackgroundJob.objects.count(), total)

                def read(log=log, row=row, total=total):
                    return (log.objects.get(pk=row.pk).status, BackgroundJob.objects.count() - total)

                self.compare(action, read, campaign)
                self.assertEqual(read(), ("pending", 1))

    def test_registration_revocation_includes_sms_and_email_even_when_tokens_change(self):
        member, event = make_member(), make_event()
        registration = make_registration(member, event, make_ticket(event))
        token = LoginLinkToken.objects.create(member=member, registration=registration, token="test-link-secret")
        action = "revoke_login_links_action"
        tool, params = selection(action, registration)
        decision = self.ok(tool, params)
        self.assertNotIn(token.token, str(decision))
        decide(decision, self.admin)
        sms = SmsLinkToken.objects.create(
            member=member,
            registration=registration,
            purpose="login",
            token_hash="opaque-hash",
            public_token="private-token",
            redirect_path="/",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.assertIn("changed", self.fails(tool, params))

        def read():
            return LoginLinkToken.objects.get(pk=token.pk).is_expired, bool(
                SmsLinkToken.objects.get(pk=sms.pk).revoked_at
            )

        self.assertEqual(read(), (False, False))
        preview, _ = self.compare(action, read, registration)
        self.assertEqual(preview["impact"], {"email_links": 1, "sms_links": 1})
        self.assertNotIn(sms.public_token, str(preview))
        self.assertEqual(read(), (True, True))

    def test_campaign_revocation_and_individual_link_actions(self):
        member = make_member()
        campaign = EmailCampaign.objects.create(subject="Hello", body="Body", audience_type="manual", status="sent")
        token = LoginLinkToken.objects.create(member=member, campaign=campaign, token="secret-signin")

        def read():
            return LoginLinkToken.objects.get(pk=token.pk).is_expired

        self.compare("revoke_login_links_action", read, campaign)
        self.assertTrue(read())
        token.save(update_fields=["expires_at"])
        self.compare("revoke_selected_action", read, token)
        self.assertTrue(read())
        sms = SmsLinkToken.objects.create(
            member=member,
            purpose="login",
            token_hash="sha-value",
            redirect_path="/",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.compare("revoke_selected_action", lambda: bool(SmsLinkToken.objects.get(pk=sms.pk).revoked_at), sms)
        sms.refresh_from_db()
        self.assertIsNotNone(sms.revoked_at)


class InvitationActions(ActionCase):
    def invite(self, number):
        return AdminInvitation.objects.create(
            invited_by=self.admin,
            email=f"test{number}@example.com",
            token=f"private-invitation-{number}",
            expires_at=timezone.now() + timedelta(hours=1),
        )

    @patch("apps.authn.services.email.send_admin_invitation_email")
    def test_invitation_actions_and_mixed_results(self, send):
        one, two = self.invite(1), self.invite(2)
        action = "resend_invitations"
        self.compare(action, lambda: [call.kwargs["invitation"] for call in send.call_args_list[-2:]], one, two)
        self.assertEqual(send.call_count, 4)
        self.assertTrue(all(call.kwargs["request"].user == self.admin for call in send.call_args_list))
        send.side_effect = [RuntimeError("Rejected"), None]
        with self.assertLogs(level="ERROR"):
            _, result = self.approved(*selection(action, one, two))
        self.assertTrue(result["partial_success"])
        self.assertIn("inviting Admin", str(result))
        self.assertNotIn("private-invitation-", str(result))
        self.compare("cancel_invitations", lambda: AdminInvitation.objects.filter(status="cancelled").count(), one, two)
        self.assertEqual(AdminInvitation.objects.filter(status="cancelled").count(), 2)

    @patch("apps.authn.services.email.send_admin_invitation_email", side_effect=RuntimeError("Rejected"))
    def test_invitation_error_does_not_copy_private_fallback_into_result_or_audit(self, send):
        obj = self.invite(1)
        with self.assertLogs(level="ERROR"):
            message = self.approved_fails(*selection("resend_invitations", obj))
        self.assertIn("inviting Admin", message)
        self.assertNotIn(obj.token, message)
        self.assertNotIn(obj.token, str(list(McpCallLog.objects.values())))
        self.assertNotIn(obj.token, str(list(McpApproval.objects.values())))
