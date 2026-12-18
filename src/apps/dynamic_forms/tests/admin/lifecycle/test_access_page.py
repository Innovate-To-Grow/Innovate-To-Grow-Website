"""The Access page: manage_access only; adding, changing and removing grants are audited; the last holder of
manage_access cannot be removed."""

from unittest.mock import patch

from apps.dynamic_forms.access import form_capabilities
from apps.dynamic_forms.constants import AuditAction
from apps.dynamic_forms.models import DynamicFormGrant
from apps.dynamic_forms.tests.helpers import make_form, make_member

from ..support import AdminCase, admin_user, form_url, grant

ALL = [
    "edit",
    "publish",
    "view_responses",
    "review_responses",
    "export_responses",
    "download_files",
    "delete_responses",
    "manage_access",
]


class AccessPageTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form = make_form(owner=self.owner)
        self.url = form_url("access", self.form)

    def owner_row(self, caps=ALL):
        return {"members": [str(self.owner.pk)], f"caps_{self.owner.pk}": caps}

    def test_page_lists_grants_and_candidates(self):
        candidate = admin_user("Cleo")
        make_member(email="plain-member@example.com")
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertEqual([row["member_id"] for row in page.context["rows"]], [str(self.owner.pk)])
        self.assertEqual([value for value, _label in page.context["candidates"]], [str(candidate.pk)])

    def test_add_change_and_remove_are_audited(self):
        reader = admin_user("Rae")
        data = {**self.owner_row(), "new_member": str(reader.pk), "caps_new": ["view_responses"]}
        self.assertRedirects(self.client.post(self.url, data), self.url, fetch_redirect_response=False)
        self.assertEqual(form_capabilities(reader, self.form), frozenset({"view_responses"}))
        data = {"members": [str(self.owner.pk), str(reader.pk)], f"caps_{self.owner.pk}": ALL}
        self.client.post(self.url, {**data, f"caps_{reader.pk}": ["view_responses", "review_responses"]})
        self.assertEqual(form_capabilities(reader, self.form), frozenset({"view_responses", "review_responses"}))
        self.client.post(self.url, data)
        self.assertFalse(DynamicFormGrant.objects.filter(form=self.form, member=reader).exists())
        actions = self.audit_actions(self.form)
        for action in (AuditAction.GRANT_ADDED, AuditAction.GRANT_CHANGED, AuditAction.GRANT_REMOVED):
            self.assertIn(action, actions)

    def test_the_last_manager_cannot_be_removed(self):
        response = self.client.post(self.url, self.owner_row(["edit"]))
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "At least one active Admin must keep", status_code=400)
        self.assertIn("manage_access", form_capabilities(self.owner, self.form))

    def test_a_former_admin_does_not_count_as_a_manager(self):
        former = grant(self.form, admin_user("Fay"), "manage_access")
        type(former).objects.filter(pk=former.pk).update(is_staff=False)
        data = {**self.owner_row(["edit"]), "members": [str(self.owner.pk), str(former.pk)]}
        response = self.client.post(self.url, {**data, f"caps_{former.pk}": ["manage_access"]})
        self.assertContains(response, "At least one active Admin must keep", status_code=400)
        self.assertIn("manage_access", form_capabilities(self.owner, self.form))

    def test_a_manager_revoked_while_the_page_was_open_cannot_save(self):
        with patch("apps.dynamic_forms.admin.form_views.grants.has_capability", return_value=False):
            response = self.client.post(self.url, {**self.owner_row(), "new_member": str(admin_user("Lu").pk)})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(DynamicFormGrant.objects.filter(form=self.form).count(), 1)

    def test_handing_over_management_returns_to_the_builder(self):
        heir = admin_user("Hal")
        data = {**self.owner_row(["edit"]), "new_member": str(heir.pk), "caps_new": ["manage_access"]}
        response = self.client.post(self.url, data)
        self.assertRedirects(
            response, f"/admin/dynamic_forms/dynamicform/{self.form.pk}/change/", fetch_redirect_response=False
        )
        self.assertEqual(form_capabilities(self.owner, self.form), frozenset({"edit"}))
        self.assertEqual(form_capabilities(heir, self.form), frozenset({"manage_access"}))

    def test_invalid_new_members_are_refused(self):
        member = make_member(email="not-admin@example.com")
        response = self.client.post(self.url, {**self.owner_row(), "new_member": str(member.pk), "caps_new": ["edit"]})
        self.assertContains(response, "Choose an active Admin to add.", status_code=400)
        heir = admin_user("Kit")
        response = self.client.post(self.url, {**self.owner_row(), "new_member": str(heir.pk)})
        self.assertContains(response, "Choose at least one capability", status_code=400)
        self.assertFalse(DynamicFormGrant.objects.filter(member__in=[member, heir]).exists())

    def test_only_managers_open_the_page(self):
        self.login(grant(self.form, admin_user("Ned"), "edit", "publish"))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.owner_row([])).status_code, 403)
        self.assertIn("manage_access", form_capabilities(self.owner, self.form))
