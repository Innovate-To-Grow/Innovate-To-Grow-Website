"""Unowned and vanished contact-email rows stay editable/deletable; secondary rows of members can be removed."""

from apps.authn.admin.members.contact.email import ContactEmailAdmin
from apps.authn.models import ContactEmail
from apps.authn.tests.admin.actions.test_admin_actions import Member, _AdminTestBase, _request


class ContactEmailAdminUnownedRowTests(_AdminTestBase):
    def setUp(self):
        super().setUp()
        self.model_admin = ContactEmailAdmin(ContactEmail, self.site)
        self.request = _request(self.rf, self.admin_user, method="post")
        self.unowned = ContactEmail.objects.create(member=None, email_address="orphan@example.com")

    def test_unowned_primary_row_is_not_frozen(self):
        readonly = self.model_admin.get_readonly_fields(self.request, self.unowned)

        self.assertFalse({"member", "email_address", "email_type"} & set(readonly))
        self.assertTrue(self.model_admin.has_delete_permission(self.request, self.unowned))

    def test_unowned_row_identity_can_be_edited(self):
        self.unowned.email_address = "renamed@example.com"

        self.model_admin.save_model(self.request, self.unowned, form=None, change=True)

        self.unowned.refresh_from_db()
        self.assertEqual(self.unowned.email_address, "renamed@example.com")

    def test_change_to_a_row_deleted_meanwhile_is_saved_as_is(self):
        stale = ContactEmail.objects.get(pk=self.unowned.pk)
        ContactEmail.objects.filter(pk=self.unowned.pk).delete()

        self.model_admin.save_model(self.request, stale, form=None, change=True)

        self.assertTrue(ContactEmail.objects.filter(email_address="orphan@example.com").exists())

    def test_unowned_row_can_be_deleted(self):
        self.model_admin.delete_model(self.request, self.unowned)

        self.assertFalse(ContactEmail.objects.filter(pk=self.unowned.pk).exists())

    def test_deleting_a_row_that_is_already_gone_is_a_no_op(self):
        stale = ContactEmail.objects.get(pk=self.unowned.pk)
        ContactEmail.objects.filter(pk=self.unowned.pk).delete()

        self.model_admin.delete_model(self.request, stale)

        self.assertFalse(ContactEmail.objects.filter(pk=self.unowned.pk).exists())

    def test_members_secondary_row_can_be_deleted_but_bulk_with_nothing_selected_does_nothing(self):
        member = Member.objects.create_user(password="t", first_name="S", last_name="E")
        secondary = ContactEmail.objects.create(
            member=member, email_address="second@example.com", email_type="secondary"
        )

        self.model_admin.delete_queryset(self.request, ContactEmail.objects.none())
        self.assertTrue(ContactEmail.objects.filter(pk=secondary.pk).exists())

        self.model_admin.delete_model(self.request, secondary)
        self.assertFalse(ContactEmail.objects.filter(pk=secondary.pk).exists())
        self.assertTrue(Member.objects.filter(pk=member.pk).exists())

    def test_bulk_delete_of_unowned_and_secondary_rows(self):
        member = Member.objects.create_user(password="t", first_name="S", last_name="E")
        secondary = ContactEmail.objects.create(
            member=member, email_address="second@example.com", email_type="secondary"
        )

        self.model_admin.delete_queryset(
            self.request, ContactEmail.objects.filter(pk__in=[secondary.pk, self.unowned.pk])
        )

        self.assertFalse(ContactEmail.objects.filter(pk__in=[secondary.pk, self.unowned.pk]).exists())
