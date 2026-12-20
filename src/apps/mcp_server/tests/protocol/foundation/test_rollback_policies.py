"""Which rows and fields a rollback never snapshots nor writes back (review items A-S7 and A-S1).

Rows: safe_orm's read denials (dynamic forms, step-up grants, the helpdesk ...), its row write denials (sign-in
contacts, challenges ...) and credentials. Fields: passwords, account status, verified flags and permission flags.
The rollback paths that apply them are tested in ``tests/audit/test_rollback_security.py``.
"""

from django.apps import apps
from django.test import SimpleTestCase

from apps.authn.models import Member
from apps.cms.models import SiteSettings
from apps.core.models import SiteMaintenanceControl
from apps.core.services.db_tools.safe_orm.safety import is_model_denied
from apps.event.models import EventRegistration
from apps.helpdesk.models import AssignmentGroup
from apps.mcp_server.services.audit.policies import closed_value, is_restorable, security_fields
from apps.mcp_server.services.audit.snapshots import lost_on_rollback
from apps.mcp_server.services.tools.admin.bridge.exposure import DEDICATED_TOOLS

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
