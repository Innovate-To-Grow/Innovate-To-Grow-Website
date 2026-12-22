"""find_members and get_member: the member admin's search and permission, contact details, no account secrets."""

import uuid
from unittest.mock import patch

from apps.authn.admin.members.member.admin import MemberAdmin
from apps.authn.models import ContactEmail, ContactPhone, Member
from apps.event.models import EventRegistration, Ticket
from apps.event.tests.helpers import make_event

from ...cms_tools.base import CmsToolTestCase

SECRET_KEYS = {"password", "is_staff", "is_superuser", "user_permissions", "groups", "profile_image"}


def make_member(first, last, email, *, phone=None, organization="", **extra) -> Member:
    member = Member.objects.create_user(
        first_name=first, last_name=last, organization=organization, is_active=True, password="pw-Member-1!", **extra
    )
    ContactEmail.objects.create(member=member, email_address=email, email_type="primary", verified=True)
    if phone:
        ContactPhone.objects.create(member=member, phone_number=phone, verified=True)
    return member


class FindMembersTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.jane = make_member("Jane", "Doe", "jdoe@example.edu", phone="2095550100", organization="UC Merced")
        ContactEmail.objects.create(member=self.jane, email_address="jane.alt@example.org", email_type="secondary")
        self.john = make_member("John", "Smith", "jsmith@example.com", organization="Acme")

    def names(self, query, **arguments):
        return [m["name"] for m in self.call("find_members", query=query, **arguments)["members"]]

    def test_finds_by_name_email_phone_and_organization(self):
        self.assertEqual(self.names("Jane Doe"), ["Jane Doe"])
        self.assertEqual(self.names("jane.alt@"), ["Jane Doe"])
        self.assertEqual(self.names("(209) 555-0100"), ["Jane Doe"])
        self.assertEqual(self.names("acme"), ["John Smith"])

    def test_returns_contact_details_and_never_account_secrets(self):
        member = self.call("find_members", query="jdoe@example.edu")["members"][0]

        self.assertEqual(member["id"], str(self.jane.pk))
        self.assertEqual(member["organization"], "UC Merced")
        self.assertEqual([e["address"] for e in member["emails"]], ["jdoe@example.edu", "jane.alt@example.org"])
        self.assertTrue(member["emails"][0]["is_primary"])
        self.assertEqual(
            member["phones"], [{"number": "2095550100", "region": "1-US", "verified": True, "subscribed": False}]
        )
        self.assertTrue(member["admin_url"].endswith(f"/admin/authn/member/{self.jane.pk}/change/"))
        self.assertFalse(SECRET_KEYS & set(member))

    def test_limit_and_more(self):
        data = self.call("find_members", query="example", limit=1)

        self.assertEqual(len(data["members"]), 1)
        self.assertTrue(data["more"])
        self.assertEqual(len(self.call("find_members", query="example", limit="x")["members"]), 2)

    def test_an_empty_query_is_refused(self):
        self.assertIn("Give a query", self.call_error("find_members", query="  "))

    def test_refused_without_view_permission(self):
        with patch.object(MemberAdmin, "has_view_or_change_permission", return_value=False):
            message = self.call_error("find_members", query="jane")

        self.assertIn("does not allow you to view", message)


class GetMemberTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.jane = make_member("Jane", "Doe", "jdoe@example.edu")

    def test_reads_one_member_with_registration_count(self):
        event = make_event()
        EventRegistration.objects.create(
            member=self.jane, event=event, ticket=Ticket.objects.create(event=event, name="GA")
        )

        data = self.call("get_member", member_id=str(self.jane.pk))

        self.assertEqual((data["name"], data["event_registrations"]), ("Jane Doe", 1))
        self.assertIn("last_login", data)
        self.assertFalse(SECRET_KEYS & set(data))

    def test_id_errors(self):
        self.assertIn("must be a member's id", self.call_error("get_member", member_id="jane"))
        self.assertIn("No member has that id", self.call_error("get_member", member_id=str(uuid.uuid4())))
