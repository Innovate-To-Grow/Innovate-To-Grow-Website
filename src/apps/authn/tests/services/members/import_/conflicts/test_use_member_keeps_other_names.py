"""A "use this member" choice (C3/C4) never renames a member the row's name does not fit (audit s01-02)."""

from apps.authn.models import ContactEmail
from apps.authn.tests.services.members.import_.conflicts.test_conflicts import UUID_HEADERS, uuid_row
from apps.authn.tests.services.members.import_.helpers import ImportTestCase, row


class UseMemberKeepsOtherNamesTests(ImportTestCase):
    def setUp(self):
        super().setUp()
        self.bob = self.member("Bob", "Jones", "bob@example.org")

    def test_uuid_email_mismatch_choice_by_email_keeps_the_other_persons_name(self):
        # The row is Ada Lovelace's (her UUID) with Bob's address typed into it.
        (outcome,) = self.apply(
            [uuid_row("bob@example.org", self.ada.pk, Organization="Org A")],
            {2: (f"use_member:{self.bob.pk}", [])},
            UUID_HEADERS,
        )
        self.assertEqual(outcome.outcome, "updated")
        self.bob.refresh_from_db()
        self.assertEqual((self.bob.first_name, self.bob.last_name), ("Bob", "Jones"))
        self.assertIn("is not applied", " ".join(outcome.notes))

    def test_ambiguous_address_choice_keeps_the_other_persons_name(self):
        other = self.member("Zed", "Zimmer", "zed@example.org")
        ContactEmail.objects.filter(member=other).update(email_address="BOB@example.org")
        (outcome,) = self.apply([row("bob@example.org")], {2: (f"use_member:{self.bob.pk}", [])})
        self.assertIn(outcome.outcome, ("updated", "no_change"))
        self.bob.refresh_from_db()
        self.assertEqual((self.bob.first_name, self.bob.last_name), ("Bob", "Jones"))

    def test_same_person_still_gets_the_sheet_profile(self):
        (outcome,) = self.apply(
            [row("bob@example.org", First_Name="Robert", Last_Name="Jones", Organization="Org B")],
            {2: (f"use_member:{self.bob.pk}", [])},
        )
        self.bob.refresh_from_db()
        self.assertEqual((outcome.outcome, self.bob.organization), ("updated", "Org B"))
