"""A rollback never writes back what only guarded admin paths may change (review items A-S1 and A-S7).

Rows: safe_orm's read denials (dynamic forms, step-up grants, the helpdesk ...), its row write denials (sign-in
contacts, challenges ...) and credentials are never snapshotted nor restored. Fields: passwords, account status,
verified flags and permission flags are left out of every snapshot, never written to an existing row (forced or not,
whatever an older snapshot holds) and closed on a recreated one.
"""

import json
from datetime import timedelta

from django.apps import apps
from django.contrib.auth.models import Group
from django.core import serializers
from django.core.serializers.json import DjangoJSONEncoder
from django.test import SimpleTestCase
from django.utils import timezone

from apps.authn.models import AccountStepUpGrant, Member
from apps.cms.models import SiteSettings
from apps.core.models import SiteMaintenanceControl
from apps.core.services.db_tools.safe_orm.safety import is_model_denied
from apps.dynamic_forms.models import DynamicForm, DynamicFormGrant
from apps.event.models import EventRegistration
from apps.helpdesk.models import AssignmentGroup
from apps.mcp_server.models import McpChange
from apps.mcp_server.services.audit.policies import (
    LEFT_OUT_NOTE,
    WITHHELD_NOTE,
    closed_value,
    is_restorable,
    lost_on_rollback,
    security_fields,
)
from apps.mcp_server.services.audit.rollback import RollbackError, rollback_call
from apps.mcp_server.services.audit.snapshots import rows_for_delete
from apps.mcp_server.services.tools.admin.bridge.exposure import DEDICATED_TOOLS
from apps.mcp_server.tests.helpers import make_admin

from .base import RollbackCase

MEMBER_SECURITY = {
    "password",
    "last_login",
    "is_active",
    "registration_pending",
    "is_staff",
    "is_superuser",
    "groups",
    "user_permissions",
}


def older_record(row) -> dict:
    """A record as a snapshot taken before security fields were left out holds it."""
    return json.loads(json.dumps(serializers.serialize("python", [row]), cls=DjangoJSONEncoder))[0]


def withheld_note(ctx) -> str:
    return next(note for note in ctx.side_effects if note.startswith(WITHHELD_NOTE.split("{")[0]))


class RestorableModelsTest(SimpleTestCase):
    def test_every_model_safe_orm_denies_reading_is_never_restored(self):
        for model in apps.get_models(include_auto_created=True):
            if is_model_denied(model, write=False) and model._meta.label_lower not in DEDICATED_TOOLS:
                with self.subTest(model=model._meta.label_lower):
                    self.assertFalse(is_restorable(model))

    def test_sign_in_rows_dynamic_forms_and_their_links_are_never_restored(self):
        never = (
            "authn.accountstepupgrant",
            "authn.contactemail",
            "authn.contactphone",
            "authn.emailauthchallenge",
            "core.legacyaccessgrant",
            "dynamic_forms.dynamicform",
            "dynamic_forms.dynamicformgrant",
            "helpdesk.ticket",
            "authn.member_groups",
            "helpdesk.assignmentgroup_members",
        )
        for label in never:
            with self.subTest(label=label):
                self.assertFalse(is_restorable(apps.get_model(label)))
        for label in ("authn.member", "cms.cmspage", "cms.cmsblock", "mail.emailcampaign_selected_members"):
            with self.subTest(label=label):
                self.assertTrue(is_restorable(apps.get_model(label)))


class SecurityFieldsTest(SimpleTestCase):
    def test_the_members_sign_in_state_and_permissions(self):
        self.assertEqual(security_fields(Member), MEMBER_SECURITY)

    def test_verified_flags_and_secrets_but_not_the_design_tokens(self):
        self.assertLessEqual({"phone_verified", "secondary_email_verified"}, security_fields(EventRegistration))
        self.assertIn("bypass_password", security_fields(SiteMaintenanceControl))
        self.assertNotIn("design_tokens", security_fields(SiteSettings))

    def test_a_many_to_many_whose_links_are_never_restored(self):
        self.assertIn("members", security_fields(AssignmentGroup))

    def test_closed_values_sign_nobody_in(self):
        field = Member._meta.get_field
        self.assertFalse(Member(password=closed_value(field("password"))).has_usable_password())
        self.assertIs(closed_value(field("is_active")), False)
        self.assertIsNone(closed_value(field("last_login")))

    def test_lost_on_rollback_names_labels_and_fields_never_values(self):
        member, email = ("authn.member", "1"), ("authn.contactemail", "2")
        before = {member: (True, {"is_active": True, "password": "x"}), email: (False, {"email_address": "a"})}
        after = {member: (True, {"is_active": False, "password": "x"}), ("authn.contactemail", "3"): (False, {})}
        self.assertEqual(lost_on_rollback(before, after), ["authn.contactemail", "authn.member (is_active)"])
        self.assertEqual(lost_on_rollback({}, {member: (True, {"is_active": True})}), [])
        self.assertEqual(lost_on_rollback(before, before), [])


class SecurityFieldsNeverWrittenTest(RollbackCase):
    def setUp(self):
        super().setUp()
        self.member = make_admin("member@example.com", first_name="Ada")
        self.member.set_password("Old-Secret-123!")
        self.member.save()

    def rename(self, obj):
        obj.first_name = "Eve"
        obj.save()

    def assert_signed_out_and_inactive(self, member):
        self.assertFalse(member.is_active)
        self.assertFalse(member.is_staff)
        self.assertFalse(member.is_superuser)

    def test_an_update_rollback_restores_data_but_never_the_account_state(self):
        def change(obj):
            self.rename(obj)
            obj.is_active = False
            obj.set_password("New-Secret-123!")
            obj.save()

        self.record_update(self.member, change)

        self.assertTrue(self.ctx.partial)
        self.assertIn("authn.member (", withheld_note(self.ctx))
        self.assertIn("is_active", withheld_note(self.ctx))
        self.assertTrue(rollback_call(self.call, actor=self.admin)["rolled_back"])
        member = Member.objects.get(pk=self.member.pk)
        self.assertEqual(member.first_name, "Ada")
        self.assert_signed_out_and_inactive(member)
        self.assertTrue(member.check_password("New-Secret-123!"))

    def test_a_forced_rollback_never_writes_them_either(self):
        self.record_update(self.member, self.rename)
        self.assertFalse(self.ctx.partial)
        Member.objects.filter(pk=self.member.pk).update(
            is_active=False, is_staff=False, is_superuser=False, last_name="Later"
        )

        self.assertFalse(rollback_call(self.call, actor=self.admin)["rolled_back"])
        result = rollback_call(self.call, actor=self.admin, force=True)

        self.assertTrue(result["rolled_back"])
        member = Member.objects.get(pk=self.member.pk)
        self.assertEqual((member.first_name, member.last_name), ("Ada", ""))
        self.assert_signed_out_and_inactive(member)

    def test_an_older_snapshot_holding_them_never_writes_them(self):
        change = self.record_update(self.member, self.rename)
        record = older_record(self.member)
        record["fields"].update(first_name="Ada", is_active=True, is_staff=True, is_superuser=True)
        record["fields"]["groups"] = [Group.objects.create(name="Editors").pk]
        McpChange.objects.filter(pk=change.pk).update(before=[record])
        Member.objects.filter(pk=self.member.pk).update(is_active=False, is_staff=False, is_superuser=False)
        Member.objects.filter(pk=self.member.pk).update(password="!unusable")

        self.assertTrue(rollback_call(self.call, actor=self.admin, force=True)["rolled_back"])

        member = Member.objects.get(pk=self.member.pk)
        self.assertEqual(member.first_name, "Ada")
        self.assert_signed_out_and_inactive(member)
        self.assertEqual(member.password, "!unusable")
        self.assertFalse(member.groups.exists())

    def test_an_older_record_of_only_those_fields_writes_nothing(self):
        change = self.record_update(self.member, self.rename)
        record = {**older_record(self.member), "fields": {"is_active": True, "password": "!old"}}
        McpChange.objects.filter(pk=change.pk).update(before=[record])
        Member.objects.filter(pk=self.member.pk).update(is_active=False)

        self.assertTrue(rollback_call(self.call, actor=self.admin, force=True)["rolled_back"])

        member = Member.objects.get(pk=self.member.pk)
        self.assertEqual((member.first_name, member.is_active), ("Eve", False))
        self.assertTrue(member.check_password("Old-Secret-123!"))

    def test_a_note_is_given_once_per_call(self):
        self.member.groups.add(Group.objects.create(name="Editors"))
        rows = rows_for_delete([self.member])
        self.ctx.begin_change("delete", "authn.member", rows)
        self.ctx.begin_change("delete", "authn.member", rows)

        self.assertEqual(len(self.ctx.side_effects), 1)
        self.assertIn("authn.member_groups", self.ctx.side_effects[0])

    def test_a_recreated_member_is_signed_out_inactive_and_without_permissions(self):
        self.member.groups.add(Group.objects.create(name="Editors"))
        pk = self.member.pk

        self.record_delete(self.member)

        self.assertIn("authn.member_groups", self.ctx.side_effects[0])
        for name in ("groups", "is_active", "is_staff", "password"):
            self.assertIn(name, withheld_note(self.ctx))
        self.assertTrue(rollback_call(self.call, actor=self.admin)["rolled_back"])
        member = Member.objects.get(pk=pk)
        self.assertEqual(member.first_name, "Ada")
        self.assert_signed_out_and_inactive(member)
        self.assertFalse(member.has_usable_password())
        self.assertFalse(member.groups.exists())

    def test_creating_a_member_stays_fully_reversible(self):
        created = make_admin("created@example.com")

        self.record_create(created)

        self.assertFalse(self.ctx.partial)
        rollback_call(self.call, actor=self.admin)
        self.assertFalse(Member.objects.filter(pk=created.pk).exists())


class ProtectedRowsNeverRestoredTest(RollbackCase):
    def setUp(self):
        super().setUp()
        self.member = make_admin("granted@example.com")
        expires = timezone.now() + timedelta(minutes=5)
        self.grant = AccountStepUpGrant.objects.create(
            member=self.member, secret_hash="0" * 64, channel=AccountStepUpGrant.Channel.EMAIL, expires_at=expires
        )
        DynamicFormGrant.objects.create(
            form=DynamicForm.objects.create(slug="intake", title="Intake"), member=self.member
        )

    def test_a_delete_leaves_step_up_grants_and_dynamic_form_rows_out(self):
        pk = self.member.pk

        change = self.record_delete(self.member)

        labels = {record["model"] for record in change.before}
        self.assertFalse(labels & {"authn.accountstepupgrant", "dynamic_forms.dynamicformgrant"})
        self.assertTrue(self.ctx.side_effects[0].startswith(LEFT_OUT_NOTE.split("{")[0]))
        self.assertIn("authn.accountstepupgrant", self.ctx.side_effects[0])
        self.assertIn("dynamic_forms.dynamicformgrant", self.ctx.side_effects[0])
        self.assertTrue(rollback_call(self.call, actor=self.admin)["rolled_back"])
        self.assertTrue(Member.objects.filter(pk=pk).exists())
        self.assertFalse(AccountStepUpGrant.objects.filter(member_id=pk).exists())
        self.assertFalse(DynamicFormGrant.objects.filter(member_id=pk).exists())

    def test_an_update_that_changes_a_protected_row_is_partial(self):
        def change(obj):
            AccountStepUpGrant.objects.filter(pk=self.grant.pk).update(revoked_at=timezone.now())

        self.record_update(self.member, change, extra_rows=[self.grant])

        self.assertTrue(self.ctx.partial)
        self.assertIn("authn.accountstepupgrant", withheld_note(self.ctx))

    def test_an_older_snapshot_of_a_protected_row_is_refused(self):
        record = older_record(self.grant)
        McpChange.objects.create(
            call=self.call, operation="delete", model_label="authn.accountstepupgrant", before=[record], after=[]
        )
        self.grant.delete()

        with self.assertRaisesMessage(RollbackError, "never writes"):
            rollback_call(self.call, actor=self.admin)
        self.assertFalse(AccountStepUpGrant.objects.exists())
