"""Access changes on the builder page: ``validate_live_access`` guards the published version, a user without
``edit`` cannot strand the draft, and draft settings errors land on their own fields."""

from django.urls import reverse

from apps.dynamic_forms.services.lifecycle import LifecycleError, save_draft, validate_live_access
from apps.dynamic_forms.tests.helpers import make_form, make_published_form, sample_items

from ..support import AdminCase, admin_user, builder_data, grant

MEMBER_ONLY = {"allow_save_resume": True}


def change_url(form):
    return reverse("admin:dynamic_forms_dynamicform_change", args=[form.pk])


class ValidateLiveAccessTests(AdminCase):
    def test_unpublished_forms_and_unchanged_modes_pass(self):
        validate_live_access(make_form(owner=self.owner, settings=MEMBER_ONLY), access_mode="public")
        form, _version = make_published_form(owner=self.owner, access_mode="login_required", settings=MEMBER_ONLY)
        validate_live_access(form)
        validate_live_access(form, access_mode="restricted")

    def test_a_new_problem_is_refused(self):
        form, _version = make_published_form(owner=self.owner, access_mode="login_required", settings=MEMBER_ONLY)
        with self.assertRaises(LifecycleError) as caught:
            validate_live_access(form, access_mode="public")
        self.assertEqual(caught.exception.code, "live_access")
        self.assertIn("access_mode", caught.exception.errors)


class AccessChangeWithoutEditTests(AdminCase):
    def test_publisher_cannot_strand_the_draft(self):
        form, _version = make_published_form(owner=self.owner, access_mode="login_required")
        save_draft(
            form, items=sample_items(), settings=MEMBER_ONLY, expected_revision=form.draft_revision, actor=self.owner
        )
        self.login(grant(form, admin_user("Pat"), "publish"))
        page = self.client.get(change_url(form))
        response = self.client.post(change_url(form), builder_data(page, access_mode="public"))
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Someone who can edit the questions", str(response.context["adminform"].form.errors["access_mode"])
        )
        form.refresh_from_db()
        self.assertEqual(form.access_mode, "login_required")

    def test_publisher_changes_access_when_nothing_needs_sign_in(self):
        form, _version = make_published_form(owner=self.owner, access_mode="login_required")
        self.login(grant(form, admin_user("Pip"), "publish"))
        page = self.client.get(change_url(form))
        self.assertEqual(self.client.post(change_url(form), builder_data(page, access_mode="public")).status_code, 302)
        form.refresh_from_db()
        self.assertEqual(form.access_mode, "public")


class SettingsErrorTests(AdminCase):
    def test_settings_errors_are_shown_on_their_fields(self):
        form = make_form(owner=self.owner)
        page = self.client.get(change_url(form))
        response = self.client.post(change_url(form), builder_data(page, limit_mode="one_per_email", limit_field_id=""))
        self.assertEqual(response.status_code, 200)
        self.assertIn("limit_mode", response.context["adminform"].form.errors)
        too_long = builder_data(page, confirmation_type="redirect", redirect_url="/" + "a" * 600)
        errors = self.client.post(change_url(form), too_long).context["adminform"].form.errors["redirect_url"]
        self.assertEqual(len(errors), 1)  # only the field's own length error, not "a redirect URL is required"
        data = builder_data(page, confirmation_type="redirect", redirect_url="javascript:alert(1)")
        response = self.client.post(change_url(form), data)
        self.assertIn("redirect_url", response.context["adminform"].form.errors)
        form.refresh_from_db()
        self.assertEqual(form.draft_revision, 1)
