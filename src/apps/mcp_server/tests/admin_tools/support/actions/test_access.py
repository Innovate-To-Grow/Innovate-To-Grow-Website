from django.utils import timezone

from apps.authn.models import ContactEmail, ContactPhone, Member, RSAKeypair
from apps.dynamic_forms.models import DynamicFormAuditEvent, DynamicFormResponse
from apps.dynamic_forms.tests.admin.support.factories import admin_user, grant, respond
from apps.dynamic_forms.tests.helpers import make_published_form
from apps.event.tests.helpers import make_member
from apps.mail.models import SmsOptOut
from apps.mcp_server.models import McpApproval, McpCallLog

from .browser import ActionCase, selection


class AccessActions(ActionCase):
    def test_member_activation_and_contacts(self):
        member = make_member()

        def active():
            return Member.objects.get(pk=member.pk).is_active

        self.compare("deactivate_members", active, member)
        self.assertFalse(active())
        self.compare("activate_members", active, member)
        self.assertTrue(active())
        other = ContactEmail.objects.create(member=member, email_address="next@example.com", email_type="secondary")

        def contacts():
            return list(member.contact_emails.order_by("pk").values_list("email_type", "verified", "subscribe"))

        for action in ("toggle_subscribe", "mark_verified", "mark_unverified", "mark_verified", "make_primary"):
            with self.subTest(action=action):
                self.compare(action, contacts, other)
        other.refresh_from_db()
        self.assertEqual(other.email_type, "primary")
        phone = ContactPhone.objects.create(member=member, phone_number="2095550122", region="1-US", verified=True)
        self.compare("mark_unverified", lambda: ContactPhone.objects.get(pk=phone.pk).verified, phone)
        phone.refresh_from_db()
        self.assertFalse(phone.verified)

    def test_rotation_deactivation_and_credential_protection(self):
        row = RSAKeypair.objects.create(name="Local key", is_active=True)

        def read():
            return sorted(RSAKeypair.objects.filter(name=row.name).values_list("is_active", flat=True))

        preview, result = self.compare("regenerate_keys", read, row)
        self.assertEqual(read(), [False, True])
        new = RSAKeypair.objects.get(name=row.name, is_active=True)
        self.compare("deactivate_keypairs", read, new)
        self.assertEqual(read(), [False, False])
        for value in (preview, result, list(McpApproval.objects.values()), list(McpCallLog.objects.values())):
            self.assertNotIn("PRIVATE KEY", str(value))

    def test_sms_lifting_only_applies_to_staff_denials(self):
        staff, aws = [
            SmsOptOut.objects.create(phone_number=f"+1202555011{i}", source=source, opted_out_at=timezone.now())
            for i, source in enumerate(["staff", "aws"])
        ]

        def read():
            return set(SmsOptOut.objects.filter(cleared_at__isnull=False).values_list("pk", flat=True))

        self.compare("lift_staff_opt_outs", read, staff, aws)
        self.assertEqual(read(), {staff.pk})

    def test_response_discovery_and_action_follow_review_grants(self):
        form, version = make_published_form(owner=admin_user())
        row = respond(form, version)
        model = row._meta.label
        name = model + ".mark_reviewed"

        def operations():
            return {op["operation"] for op in self.ok("list_admin_capabilities", {"model": model})["operations"]}

        self.assertNotIn(name, operations())
        self.fails("describe_admin_capability", {"operation": name})
        self.fails(*selection("mark_reviewed", row))
        grant(form, self.admin, "view_responses", "review_responses")
        self.assertIn(name, operations())

        def read():
            record = DynamicFormResponse.objects.get(pk=row.pk)
            count = DynamicFormAuditEvent.objects.filter(actor=self.admin, action="response_reviewed").count()
            return record.reviewed, record.reviewed_by, count

        self.compare("mark_reviewed", read, row)
        self.assertEqual(read(), (True, self.admin, 1))
        self.compare("mark_unreviewed", read, row)
        self.assertEqual(read(), (False, None, 2))
