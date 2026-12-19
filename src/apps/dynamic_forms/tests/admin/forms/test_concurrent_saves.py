"""Two admins with the builder open: a save of the form's own fields (title, limits, schedule...) is covered by the
same revision as the draft, so the second save is refused as stale instead of silently undoing the first."""

from django.urls import reverse

from apps.dynamic_forms.models import DynamicForm
from apps.dynamic_forms.tests.helpers import make_form, make_published_form

from ..support import AdminCase, admin_user, builder_data, grant

STALE = "Someone else saved this form after you opened it. Your edits are still here; review them and save again."


def change_url(form):
    return reverse("admin:dynamic_forms_dynamicform_change", args=[form.pk])


class ConcurrentFormFieldSaveTests(AdminCase):
    def test_a_later_save_of_other_form_fields_cannot_undo_an_earlier_one(self):
        form = make_form(owner=self.owner)
        url = change_url(form)
        page_a = self.client.get(url)
        page_b = self.client.get(url)
        first = self.client.post(url, builder_data(page_b, max_responses="100"))
        self.assertEqual(first.status_code, 302)
        self.assertEqual(DynamicForm.objects.get(pk=form.pk).draft_revision, 2)

        second = self.client.post(url, builder_data(page_a, title="Renamed"))
        self.assertEqual(second.status_code, 200)
        self.assertContains(second, STALE)
        self.assertContains(second, 'value="Renamed"')
        self.assertEqual(second.context["builder_revision"], 2)
        form.refresh_from_db()
        self.assertEqual((form.max_responses, form.title), (100, "Project Proposal"))

        # Saving again from the re-rendered page (now at the current revision) wins, with both changes kept when the
        # admin keeps the other's value.
        retry = self.client.post(url, builder_data(second, title="Renamed", max_responses="100"))
        self.assertEqual(retry.status_code, 302)
        form.refresh_from_db()
        self.assertEqual((form.max_responses, form.title, form.draft_revision), (100, "Renamed", 3))

    def test_a_publisher_without_edit_is_checked_too(self):
        form, _version = make_published_form(owner=self.owner)
        url = change_url(form)
        publisher = self.login(grant(form, admin_user("Pam"), "publish"))
        page_publisher = self.client.get(url)
        self.login(self.owner)
        owner_save = self.client.post(url, builder_data(self.client.get(url), closed_message="Closed"))
        self.assertEqual(owner_save.status_code, 302)

        self.login(publisher)
        response = self.client.post(url, builder_data(page_publisher, max_responses="5"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, STALE)
        form.refresh_from_db()
        self.assertEqual((form.closed_message, form.max_responses), ("Closed", None))

    def test_an_unchanged_save_needs_no_current_revision(self):
        form = make_form(owner=self.owner)
        url = change_url(form)
        page = self.client.get(url)
        self.client.post(url, builder_data(self.client.get(url), max_responses="7"))
        self.assertEqual(self.client.post(url, builder_data(page, max_responses="7")).status_code, 302)
        self.assertEqual(DynamicForm.objects.get(pk=form.pk).draft_revision, 2)

    def test_a_missing_or_malformed_revision_is_stale(self):
        form = make_form(owner=self.owner)
        url = change_url(form)
        for revision in ("abc", None):
            with self.subTest(revision=revision):
                data = builder_data(self.client.get(url), title="Renamed", draft_revision=revision)
                self.assertContains(self.client.post(url, data), STALE)
        self.assertEqual(DynamicForm.objects.get(pk=form.pk).title, "Project Proposal")
