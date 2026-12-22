"""Deleting a member who has a primary email: the member's own addresses and phones go with them.

The Contact Emails admin refuses to delete an owned primary on its own, and Django's delete page asks the admin of
every cascaded row for permission, so the member delete page and "Delete selected members" used to answer 403.
"""

from django.test import override_settings
from django.urls import reverse

from apps.authn.models import ContactEmail, ContactPhone, Member
from apps.authn.tests.admin.members.security.admins.fixtures import AdminPeersCase


def add_contacts(member, local_part):
    ContactEmail.objects.create(
        member=member, email_address=f"{local_part}@example.org", email_type="primary", verified=True
    )
    ContactEmail.objects.create(member=member, email_address=f"{local_part}.alt@example.org", email_type="secondary")
    ContactPhone.objects.create(member=member, phone_number=f"209555{len(local_part):04d}")


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class MemberWithPrimaryDeleteTests(AdminPeersCase):
    def setUp(self):
        super().setUp()
        add_contacts(self.regular, "reg.ular")
        self.second = Member.objects.create_user(password="StrongPass123!", first_name="Sec", last_name="Ond")
        add_contacts(self.second, "sec.ond.member")

    def assert_gone(self, *members):
        for member in members:
            self.assertFalse(Member.objects.filter(pk=member.pk).exists())
            self.assertFalse(ContactEmail.objects.filter(member_id=member.pk).exists())
            self.assertFalse(ContactPhone.objects.filter(member_id=member.pk).exists())

    def test_the_delete_page_lists_the_contacts_without_lacking_permissions(self):
        response = self.client.get(reverse("admin:authn_member_delete", args=[self.regular.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.context["perms_lacking"]), set())
        self.assertIn("reg.ular@example.org", response.content.decode())

    def test_single_delete_removes_the_member_and_their_contacts(self):
        response = self.client.post(reverse("admin:authn_member_delete", args=[self.regular.pk]), {"post": "yes"})

        self.assertEqual(response.status_code, 302)
        self.assert_gone(self.regular)

    def test_another_admin_with_a_primary_can_be_deleted(self):
        response = self.client.post(reverse("admin:authn_member_delete", args=[self.other_admin.pk]), {"post": "yes"})

        self.assertEqual(response.status_code, 302)
        self.assert_gone(self.other_admin)

    def test_bulk_delete_removes_every_selected_member(self):
        response = self.changelist_action("delete_selected", [self.regular, self.second], post="yes")

        self.assertEqual(response.status_code, 302)
        self.assert_gone(self.regular, self.second)

    def test_the_bulk_confirmation_page_lacks_no_permission(self):
        response = self.changelist_action("delete_selected", [self.regular, self.second])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.context["perms_lacking"]), set())

    def test_bulk_delete_still_refuses_your_own_account(self):
        self.changelist_action("delete_selected", [self.regular, self.admin], post="yes")

        self.assertTrue(Member.objects.filter(pk__in=[self.regular.pk, self.admin.pk]).count() == 2)


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class PrimaryEmailDirectDeleteTests(AdminPeersCase):
    def setUp(self):
        super().setUp()
        add_contacts(self.regular, "reg.ular")
        self.primary = ContactEmail.objects.get(member=self.regular, email_type="primary")

    def test_the_contact_email_delete_page_still_refuses_an_owned_primary(self):
        url = reverse("admin:authn_contactemail_delete", args=[self.primary.pk])

        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.assertTrue(ContactEmail.objects.filter(pk=self.primary.pk).exists())

    def test_bulk_delete_of_contact_emails_still_refuses_an_owned_primary(self):
        self.client.post(
            reverse("admin:authn_contactemail_changelist"),
            {"action": "delete_selected", "_selected_action": [str(self.primary.pk)], "index": "0", "post": "yes"},
        )

        self.assertTrue(ContactEmail.objects.filter(pk=self.primary.pk).exists())
        self.assertTrue(Member.objects.filter(pk=self.regular.pk).exists())
