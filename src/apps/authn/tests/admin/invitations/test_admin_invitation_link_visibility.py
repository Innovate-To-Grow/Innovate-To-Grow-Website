"""An invitation's acceptance link (a login credential) is shown only to the Admin who sent it."""

from unittest.mock import patch

from django.utils import timezone

from apps.authn.admin.security.invitation import AdminInvitationAdmin
from apps.authn.models import AdminInvitation, ContactEmail, Member
from apps.authn.tests.admin.actions.test_admin_actions import _AdminTestBase, _request

SEND = "apps.authn.services.email.send_admin_invitation_email"


class AdminInvitationLinkVisibilityTests(_AdminTestBase):
    def setUp(self):
        super().setUp()
        self.model_admin = AdminInvitationAdmin(AdminInvitation, self.site)
        self.other_admin = Member.objects.create_superuser(
            password="admin456", first_name="Other", last_name="Admin", is_staff=True, is_active=True
        )
        ContactEmail.objects.create(
            member=self.other_admin, email_address="other-admin@example.com", email_type="primary", verified=True
        )

    def invitation(self, *, status=AdminInvitation.Status.PENDING, days=7, invited_by=None):
        return AdminInvitation.objects.create(
            email="invitee@example.com",
            role=AdminInvitation.Role.ADMIN,
            token=AdminInvitation.generate_token(),
            invited_by=invited_by or self.admin_user,
            status=status,
            expires_at=timezone.now() + timezone.timedelta(days=days),
        )

    def viewed_by(self, user, invitation):
        return self.model_admin.get_object(_request(self.rf, user), str(invitation.pk))

    def test_sender_sees_the_acceptance_link(self):
        invitation = self.invitation()

        link = self.model_admin.invitation_link(self.viewed_by(self.admin_user, invitation))

        self.assertIn(invitation.token, link)

    def test_other_admin_never_sees_the_link(self):
        invitation = self.invitation()

        link = self.model_admin.invitation_link(self.viewed_by(self.other_admin, invitation))

        self.assertEqual(link, "Shown only to the Admin who sent it.")

    def test_link_of_an_unusable_invitation_is_not_shown(self):
        for status, days in ((AdminInvitation.Status.CANCELLED, 7), (AdminInvitation.Status.PENDING, -1)):
            with self.subTest(status=status, days=days):
                invitation = self.invitation(status=status, days=days)
                link = self.model_admin.invitation_link(self.viewed_by(self.admin_user, invitation))
                self.assertEqual(link, "No longer valid.")

    def test_object_loaded_without_a_viewing_request_shows_no_link(self):
        invitation = self.invitation()

        self.assertEqual(self.model_admin.invitation_link(invitation), "-")

    def test_missing_object_is_returned_as_none(self):
        missing = "6c1a5f4e-1b7d-4a3e-9a2f-2f0b1d7c9e11"

        self.assertIsNone(self.model_admin.get_object(_request(self.rf, self.admin_user), missing))

    @patch(SEND, side_effect=RuntimeError("smtp down"))
    def test_failed_resend_by_another_admin_does_not_reveal_the_link(self, _send):
        invitation = self.invitation()
        request = _request(self.rf, self.other_admin)

        self.model_admin.resend_invitations(request, AdminInvitation.objects.filter(pk=invitation.pk))

        messages = self._messages(request)
        self.assertEqual(len(messages), 1)
        self.assertIn("email could not be sent to invitee@example.com", messages[0])
        self.assertIn("Its link is shown only to the Admin who sent it.", messages[0])
        self.assertNotIn(invitation.token, messages[0])

    @patch(SEND, side_effect=RuntimeError("smtp down"))
    def test_failed_resend_by_the_sender_offers_the_link(self, _send):
        invitation = self.invitation()
        request = _request(self.rf, self.admin_user)

        self.model_admin.resend_invitations(request, AdminInvitation.objects.filter(pk=invitation.pk))

        messages = self._messages(request)
        self.assertEqual(len(messages), 1)
        self.assertIn("Copy the invitation link manually", messages[0])
        self.assertIn(invitation.token, messages[0])
        self.assertNotIn("Resent", " ".join(messages))

    @patch(SEND)
    def test_resend_skips_used_invitations_without_sending(self, send):
        accepted = self.invitation(status=AdminInvitation.Status.ACCEPTED)
        request = _request(self.rf, self.admin_user)

        self.model_admin.resend_invitations(request, AdminInvitation.objects.filter(pk=accepted.pk))

        send.assert_not_called()
        accepted.refresh_from_db()
        self.assertEqual(accepted.status, AdminInvitation.Status.ACCEPTED)
        self.assertEqual(self._messages(request), ["Skipped 1 invalid, expired, or already-used invitation(s)."])

    def test_readonly_fields_are_not_duplicated(self):
        invitation = self.invitation()
        with patch.object(AdminInvitationAdmin.__mro__[1], "get_readonly_fields", return_value=("email", "created_at")):
            fields = self.model_admin.get_readonly_fields(None, obj=invitation)

        self.assertEqual(fields.count("email"), 1)
        self.assertIn("role", fields)
