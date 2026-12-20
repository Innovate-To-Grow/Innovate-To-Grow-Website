"""access.py: one admin tier for the forms list, per-form grants for everything sensitive."""

from django.core.cache import cache
from django.test import TestCase

from apps.dynamic_forms.access import (
    CAPABILITIES,
    can_use_forms_admin,
    form_capabilities,
    forms_with_capability,
    grant_all,
    has_capability,
    revoke_grant,
    set_grant,
)
from apps.dynamic_forms.models import DynamicFormAuditEvent, DynamicFormGrant
from apps.dynamic_forms.tests.helpers import make_admin, make_form, make_member


class AccessPredicateTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_admin()
        self.other_admin = make_admin(email="other@example.com")
        self.member = make_member(email="member@example.com")
        self.form = make_form(owner=self.owner)

    def test_every_admin_uses_the_forms_admin_and_nobody_else(self):
        self.assertTrue(can_use_forms_admin(self.owner))
        self.assertTrue(can_use_forms_admin(self.other_admin))
        self.assertFalse(can_use_forms_admin(self.member))
        self.assertFalse(can_use_forms_admin(None))

    def test_capabilities_come_only_from_grants(self):
        self.assertEqual(form_capabilities(self.owner, self.form), frozenset(CAPABILITIES))
        self.assertEqual(form_capabilities(self.other_admin, self.form), frozenset())
        self.assertFalse(has_capability(self.other_admin, self.form, "view_responses"))
        self.assertEqual(form_capabilities(self.owner, None), frozenset())

    def test_an_admin_who_loses_admin_status_loses_every_capability(self):
        self.owner.is_staff = False
        self.owner.save()
        self.assertEqual(form_capabilities(self.owner, self.form), frozenset())
        self.assertFalse(forms_with_capability(self.owner, "edit").exists())

    def test_a_grant_on_a_non_admin_is_ignored(self):
        DynamicFormGrant.objects.create(form=self.form, member=self.member, capabilities=list(CAPABILITIES))
        self.assertEqual(form_capabilities(self.member, self.form), frozenset())

    def test_unknown_stored_capabilities_are_ignored_and_unknown_names_refused(self):
        DynamicFormGrant.objects.create(form=self.form, member=self.other_admin, capabilities=["edit", "superpower"])
        self.assertEqual(form_capabilities(self.other_admin, self.form), frozenset({"edit"}))
        with self.assertRaises(ValueError):
            has_capability(self.other_admin, self.form, "superpower")
        with self.assertRaises(ValueError):
            forms_with_capability(self.other_admin, "superpower")

    def test_forms_with_capability_lists_granted_forms_only(self):
        second = make_form(owner=self.other_admin)
        set_grant(second, self.owner, ["view_responses"], granted_by=self.other_admin)
        self.assertEqual(set(forms_with_capability(self.owner, "view_responses")), {self.form, second})
        self.assertEqual(set(forms_with_capability(self.owner, "edit")), {self.form})
        self.assertFalse(forms_with_capability(self.member, "edit").exists())


class GrantWriteTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_admin()
        self.grantee = make_admin(email="grantee@example.com")
        self.form = make_form(owner=self.owner)

    def actions(self):
        events = DynamicFormAuditEvent.objects.filter(form=self.form).order_by("created_at")
        return [(event.action, event.details["capabilities"]) for event in events]

    def test_set_change_and_revoke_are_audited(self):
        set_grant(self.form, self.grantee, ["export_responses", "view_responses"], granted_by=self.owner)
        set_grant(self.form, self.grantee, ["view_responses", "export_responses"], granted_by=self.owner)
        set_grant(self.form, self.grantee, ["view_responses"], granted_by=self.owner)
        self.assertTrue(revoke_grant(self.form, self.grantee, actor=self.owner, capabilities=["edit"]) is False)
        self.assertTrue(revoke_grant(self.form, self.grantee, actor=self.owner))
        self.assertFalse(revoke_grant(self.form, self.grantee, actor=self.owner))
        self.assertEqual(
            self.actions(),
            [
                ("grant_added", ["view_responses", "export_responses"]),
                ("grant_changed", ["view_responses"]),
                ("grant_removed", []),
            ],
        )
        self.assertFalse(DynamicFormGrant.objects.filter(form=self.form, member=self.grantee).exists())

    def test_partial_revoke_keeps_the_rest(self):
        grant_all(self.form, self.grantee)
        revoke_grant(self.form, self.grantee, capabilities=["delete_responses", "manage_access"])
        remaining = form_capabilities(self.grantee, self.form)
        self.assertEqual(remaining, frozenset(CAPABILITIES) - {"delete_responses", "manage_access"})

    def test_only_admins_with_known_capabilities_can_be_granted(self):
        with self.assertRaises(ValueError):
            set_grant(self.form, make_member(email="m@example.com"), ["edit"])
        with self.assertRaises(ValueError):
            set_grant(self.form, self.grantee, ["fly"])
        with self.assertRaises(ValueError):
            set_grant(self.form, self.grantee, [])

    def test_grant_all_is_idempotent(self):
        grant_all(self.form, self.grantee)
        grant_all(self.form, self.grantee, granted_by=self.owner)
        grant = DynamicFormGrant.objects.get(form=self.form, member=self.grantee)
        self.assertEqual(grant.capabilities, list(CAPABILITIES))
        self.assertEqual(grant.granted_by, self.owner)
