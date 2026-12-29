from io import BytesIO
from unittest.mock import patch

from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.test import Client, override_settings
from PIL import Image

from apps.authn.models import ContactEmail, ContactPhone, Member
from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.operations.adapters import members
from apps.mcp_server.tests.helpers import McpTestClient, make_connection, make_token

from . import EXECUTE, PREVIEW, WorkflowTests, args, file


class MemberTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.member = make_member()
        self.email = self.member.contact_emails.get()

    def approve_for_replay(self, proposal):
        approval_id = proposal["approval_id"]
        path = proposal["approval_url"]
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.admin)
        self.assertNotIn("finish_in_admin", proposal["preview"])
        review = browser.get(path)
        self.assertContains(review, "Approve")
        self.assertNotContains(review, "Apply in I2G Admin")
        payload = {"decision": "approve", "confirmation_word": "approve"}
        self.assertEqual(browser.post(path, payload).status_code, 403)
        self.assertEqual(self.inspect("approval.status", approval_id=approval_id)["status"], "pending")
        csrf = browser.cookies["csrftoken"].value
        self.assertEqual(browser.post(path, {"decision": "approve", "csrfmiddlewaretoken": csrf}).status_code, 302)
        self.assertEqual(self.inspect("approval.status", approval_id=approval_id)["status"], "pending")
        self.assertEqual(browser.post(path, {**payload, "csrfmiddlewaretoken": csrf}).status_code, 302)
        self.assertEqual(self.inspect("approval.status", approval_id=approval_id)["status"], "approved")

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_add_member_without_password_and_both_inlines(self):
        params = {
            "values": {"first_name": "New", "last_name": "Account", "is_active": True},
            "inlines": {
                "authn.ContactEmail": [
                    {"values": {"email_address": "active@example.com", "verified": True, "email_type": "primary"}}
                ],
                "authn.ContactPhone": [{"values": {"phone_number": "2095550222", "region": "1-US", "subscribe": True}}],
            },
        }
        call = args("member.add_with_contacts", **params)
        pending = self.ok(EXECUTE, call)
        self.approve_for_replay(pending)
        self.assertFalse(Member.objects.filter(first_name="New", last_name="Account").exists())
        result = self.ok(EXECUTE, call)
        member = Member.objects.get(pk=result["pk"])
        self.assertFalse(member.has_usable_password())
        self.assertTrue(member.contact_emails.get().verified)
        self.assertTrue(member.contact_phones.get().subscribe)
        self.assertNotIn("password", str(result))
        status = self.inspect("approval.status", approval_id=pending["approval_id"])
        self.assertEqual((status["status"], status["execution"]), ("used", "success"))
        self.assertEqual(status["receipt"], {"pk": str(member.pk)})
        self.assertIn(
            "not editable", self.refused("member.add_with_contacts", **dict(params, values={"password2": "never"}))
        )

    def test_staff_status_is_private_and_changed_sign_in_addresses_require_new_review(self):
        params = {"pk": str(self.member.pk), "admin": True}
        before = self.inspect("member.access", **params)
        self.assertNotIn("changed_fields", before)
        self.assertNotIn("approver_note", before)
        self.assertNotIn("is_staff", str(before))
        call = args("member.access", **params)
        pending = self.ok(EXECUTE, call)
        self.assertNotIn("approver_note", pending["preview"])
        note = McpApproval.objects.get().preview["approver_note"]
        self.assertIn(self.email.email_address, note)
        self.assertIn("without Admin access", note)
        self.assertIn("full access to I2G Admin", note)
        self.assertNotIn("Removing access", note)
        ContactEmail.objects.filter(pk=self.email.pk).update(email_address="new@example.com")
        self.assertIn("changed", self.finish(pending, EXECUTE, call, fail=True))
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_staff)
        self.apply("member.access", **params)
        self.assertEqual(self.inspect("member.access", **params), before)

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_member_change_replays_lockout_rules_and_revokes_demoted_grants(self):
        self.assertIn("not editable", self.refused("member.access", pk=str(self.admin.pk), admin=False))
        pk = str(self.member.pk)
        call = args("member.access", pk=pk, admin=True)
        pending = self.ok(EXECUTE, call)
        self.approve_for_replay(pending)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_staff)
        other = McpTestClient(make_token(make_connection(self.admin)))
        other_proposal, error = other.call_json(EXECUTE, call)
        self.assertFalse(error)
        self.assertNotEqual(other_proposal["approval_id"], pending["approval_id"])
        self.assertEqual(self.ok(EXECUTE, call)["admin_role"], "admin")
        status = self.inspect("approval.status", approval_id=pending["approval_id"])
        self.assertEqual(status["receipt"], {"pk": pk, "admin_role": "admin"})
        self.assertEqual((status["status"], status["execution"]), ("used", "success"))
        value, error = other.call_json(PREVIEW, args("approval.status", approval_id=pending["approval_id"]))
        self.assertTrue(error)
        self.assertIn("different connection", value)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_staff)
        self.assertTrue(self.member.is_superuser)
        target = make_connection(self.member)
        self.apply("member.access", pk=pk, admin=False)
        latest = McpApproval.objects.latest("created_at")
        self.assertIn("ends this member's MCP connections", latest.preview["approver_note"])
        target.refresh_from_db()
        self.assertIsNotNone(target.revoked_at)
        self.assertIn(
            "cannot be written",
            self.fails("update_record", {"model": "authn.Member", "pk": pk, "values": {"is_staff": True}}),
        )

    def test_upload_and_clear_go_through_admin_image_validation(self):
        buf = BytesIO()
        Image.new("RGB", (2, 2)).save(buf, "PNG")
        data = {"model": "authn.Member", "pk": str(self.member.pk)}
        picture = file("image.png", buf.getvalue())
        self.approved("update_record", dict(data, values={"profile_image": picture}))
        self.member.refresh_from_db()
        self.assertTrue(self.member.profile_image.startswith("data:image/png"))
        for model in (McpApproval, McpCallLog):
            self.assertNotIn(picture["content_base64"], str(model.objects.last().arguments))
        self.approved("update_record", dict(data, values={"profile_image": None}))
        self.member.refresh_from_db()
        self.assertFalse(self.member.profile_image)
        self.assertIn(
            "refused", self.fails("update_record", dict(data, values={"profile_image": file("fake.jpg", b"bad image")}))
        )

    def test_contact_form_and_primary_service(self):
        new = {"member": str(self.member.pk), "email_type": "secondary", "email_address": "other@example.com"}
        self.assertIn("not editable", self.refused("authn.ContactEmail.add", values={"self_added": True}))
        self.assertIn("refused", self.refused("authn.ContactEmail.add", values=dict(new, email_address="bad")))
        pk = self.apply("authn.ContactEmail.add", values=new)["pk"]
        data = {"pk": str(self.member.pk), "contact_id": pk}
        self.assertIn("verified", self.refused("member.switch_primary", **data))
        self.apply("authn.ContactEmail.change", pk=pk, values={"subscribe": True, "verified": True})
        self.assertEqual(self.inspect("member.switch_primary", **data)["new_primary"], new["email_address"])
        self.apply("member.switch_primary", **data)
        self.email.refresh_from_db()
        self.assertEqual(self.email.email_type, "secondary")
        self.assertEqual(self.member.get_primary_email(), new["email_address"])
        self.assertTrue(LogEntry.objects.filter(user=self.admin, object_id=self.member.pk).exists())

    def test_contact_action_and_post_approval_refusal(self):
        new = ContactEmail.objects.create(
            member=self.member, email_address="other@example.com", email_type="other", verified=True
        )
        call = args("member.switch_primary", pk=str(self.member.pk), contact_id=str(new.pk))
        with patch.object(members, "switch_primary_email", side_effect=members.SwitchRefused("blocked")):
            self.assertIn("blocked", self.approved_fails(EXECUTE, call))
        for action in ("toggle_subscribe", "mark_unverified", "mark_verified", "make_primary"):
            self.apply("authn.ContactEmail." + action, pks=[str(new.pk)])
        new.refresh_from_db()
        self.assertEqual(new.email_type, "primary")
        with patch.object(type(admin.site._registry[ContactEmail]), "get_actions", return_value={}):
            self.assertIn("not available", self.refused("authn.ContactEmail.mark_verified", pks=[str(new.pk)]))

    def test_phone_cleanup_and_approved_duplicate_deletion(self):
        row = ContactPhone.objects.create(member=self.member, phone_number="2095550200", region="1-US")
        ContactPhone.objects.filter(pk=row.pk).update(phone_number="+12095550200")
        ContactPhone.objects.create(member=self.admin, phone_number="2095550200", region="1-US")
        event = make_event()
        reg = make_registration(self.member, event, make_ticket(event))
        type(reg).objects.filter(pk=reg.pk).update(attendee_phone="(209) 555-0266")
        result = self.apply("member.normalize_phones")
        self.assertEqual(result["duplicates_deleted"], 1)
        self.assertEqual(result["registrations"], 1)
        row.refresh_from_db()
        self.assertEqual(row.phone_number, "2095550200")

    def test_delete_and_opaque_read_paths(self):
        row = ContactPhone.objects.create(member=self.member, phone_number="2095550200", region="1-US")
        self.apply("authn.ContactPhone.delete_selected", pks=[str(row.pk)])
        self.assertFalse(ContactPhone.objects.filter(pk=row.pk).exists())
        for filters in ({"password": "bad"}, {"user_id": []}, {"user__password": "bad"}):
            self.assertRegex(
                self.fails(PREVIEW, args("admin.LogEntry.records", filters=filters)), "not allowed|single value"
            )
        result = self.inspect("admin.LogEntry.records", filters={"user_id": str(self.admin.pk)})
        self.assertTrue(result["records"])
        self.assertNotIn("change_message", result["columns"])
