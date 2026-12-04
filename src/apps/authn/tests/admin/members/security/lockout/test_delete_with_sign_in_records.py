"""Deleting a member who has sign-in records: their login links, SMS links and CLI tokens go with them.

Those rows have read-only admins that refuse every delete, and Django's delete page asks the admin of every cascaded
row, so a member who had ever been sent a login link could not be deleted (403). An Admin's change history and
assistant action requests are an audit trail: they still block the delete (deactivate that Admin instead).
"""

from datetime import timedelta

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.authn.models import ContactEmail, Member
from apps.authn.tests.admin.members.security.admins.fixtures import AdminPeersCase
from apps.cli_admin.models import CliAccessToken, CliAuthorizationCode
from apps.event.tests.helpers import make_event, make_registration, make_ticket
from apps.mail.models import LoginLinkToken, SmsLinkToken, TicketSms
from apps.mail.services.tokens.login_links import create_login_link


def add_sign_in_records(member, tag):
    create_login_link(member_id=member.pk, validity_days=7)
    SmsLinkToken.objects.create(
        token_hash=tag[0] * 64, purpose="login", member=member, redirect_path="/", expires_at=timezone.now()
    )
    CliAccessToken.objects.create(token_hash=tag[0] * 63 + "a", member=member)
    CliAuthorizationCode.objects.create(
        code_hash=tag[0] * 63 + "b", member=member, code_challenge="c" * 43, redirect_uri="http://127.0.0.1:9/cb"
    )


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class MemberWithSignInRecordsDeleteTests(AdminPeersCase):
    def setUp(self):
        super().setUp()
        ContactEmail.objects.create(
            member=self.regular, email_address="reg.ular@example.org", email_type="primary", verified=True
        )
        add_sign_in_records(self.regular, "regular")
        event = make_event()
        self.registration = make_registration(self.regular, event, make_ticket(event))
        create_login_link(member_id=self.regular.pk, validity_days=7, registration=self.registration)
        TicketSms.objects.create(registration=self.registration, phone_number="+12095550101", status="sent")

    def assert_gone(self, member):
        self.assertFalse(Member.objects.filter(pk=member.pk).exists())
        self.assertFalse(LoginLinkToken.objects.filter(member_id=member.pk).exists())
        self.assertFalse(SmsLinkToken.objects.filter(member_id=member.pk).exists())
        self.assertFalse(CliAccessToken.objects.filter(member_id=member.pk).exists())
        self.assertFalse(CliAuthorizationCode.objects.filter(member_id=member.pk).exists())

    def test_the_delete_page_lacks_no_permission(self):
        response = self.client.get(reverse("admin:authn_member_delete", args=[self.regular.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.context["perms_lacking"]), set())

    def test_single_delete_removes_the_member_and_their_sign_in_records(self):
        response = self.client.post(reverse("admin:authn_member_delete", args=[self.regular.pk]), {"post": "yes"})

        self.assertEqual(response.status_code, 302)
        self.assert_gone(self.regular)
        self.assertFalse(TicketSms.objects.filter(registration_id=self.registration.pk).exists())

    def test_bulk_delete_removes_the_member_and_their_sign_in_records(self):
        add_sign_in_records(self.other_admin, "other")

        response = self.changelist_action("delete_selected", [self.regular, self.other_admin], post="yes")

        self.assertEqual(response.status_code, 302)
        self.assert_gone(self.regular)
        self.assert_gone(self.other_admin)

    def test_the_login_link_admin_still_refuses_deleting_a_link_on_its_own(self):
        link = LoginLinkToken.objects.filter(member_id=self.regular.pk).first()

        response = self.client.post(reverse("admin:mail_loginlinktoken_delete", args=[link.pk]), {"post": "yes"})

        self.assertEqual(response.status_code, 403)
        self.assertTrue(LoginLinkToken.objects.filter(pk=link.pk).exists())


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class AdminWithChangeHistoryDeleteTests(AdminPeersCase):
    def setUp(self):
        super().setUp()
        LogEntry.objects.create(
            user=self.other_admin,
            content_type=ContentType.objects.get_for_model(Member),
            object_id=str(self.regular.pk),
            object_repr="Reg Ular",
            action_flag=CHANGE,
            action_time=timezone.now() - timedelta(days=1),
        )

    def test_an_admin_with_change_history_is_kept_with_their_audit_trail(self):
        url = reverse("admin:authn_member_delete", args=[self.other_admin.pk])

        self.assertEqual(set(self.client.get(url).context["perms_lacking"]), {"log entry"})
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.assertTrue(Member.objects.filter(pk=self.other_admin.pk).exists())
        self.assertTrue(LogEntry.objects.filter(user=self.other_admin).exists())
