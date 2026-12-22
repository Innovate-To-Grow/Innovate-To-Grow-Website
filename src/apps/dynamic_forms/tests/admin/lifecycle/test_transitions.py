"""Publish / Schedule / Close / Reopen / Archive / Unarchive: a GET shows the confirmation page and changes
nothing; the POST acts through the lifecycle service (which audits); refusals are explained on the page."""

from datetime import timedelta

from django.utils import timezone

from apps.dynamic_forms.constants import AuditAction, LifecycleState
from apps.dynamic_forms.services.lifecycle import close, effective_status, save_draft
from apps.dynamic_forms.tests.helpers import make_form, make_published_form, question, sample_items

from ..support import AdminCase, admin_user, form_url, grant

CHANGE = "/admin/dynamic_forms/dynamicform/{}/change/"


class PublishTests(AdminCase):
    def test_get_confirms_and_post_publishes(self):
        form = make_form(owner=self.owner)
        page = self.client.get(form_url("publish", form))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '<h2 class="text-lg font-semibold mb-4" data-df-confirm-title>Publish this form</h2>')
        self.assertContains(page, f'name="draft_revision" value="{form.draft_revision}"')
        self.assertIsNone(type(form).objects.get(pk=form.pk).published_version_id)
        response = self.client.post(form_url("publish", form), {"draft_revision": form.draft_revision})
        self.assertRedirects(response, CHANGE.format(form.pk), fetch_redirect_response=False)
        form.refresh_from_db()
        self.assertEqual((form.lifecycle_state, form.published_version.number), (LifecycleState.PUBLISHED, 1))
        self.assertIn(AuditAction.FORM_PUBLISHED, self.audit_actions(form))
        self.assertIn("was published (version 1)", self.messages_of(response)[0])

    def test_future_opening_schedules(self):
        form = make_form(owner=self.owner, opens_at=timezone.now() + timedelta(days=2))
        page = self.client.get(form_url("publish", form))
        self.assertContains(page, "Schedule this form")
        self.client.post(form_url("publish", form), {"draft_revision": form.draft_revision})
        self.assertIn(AuditAction.FORM_SCHEDULED, self.audit_actions(form))

    def test_scheduling_a_closed_form_reopens_it_at_the_opening_time(self):
        form, _version = make_published_form(owner=self.owner)
        close(form, self.owner)
        opens_at = timezone.now() + timedelta(days=1)
        type(form).objects.filter(pk=form.pk).update(opens_at=opens_at)
        form.refresh_from_db()
        page = self.client.get(form_url("publish", form))
        self.assertContains(page, "Scheduling reopens it")
        response = self.client.post(form_url("publish", form), {"draft_revision": form.draft_revision})
        self.assertIn("was scheduled", self.messages_of(response)[0])
        form.refresh_from_db()
        self.assertEqual((form.lifecycle_state, form.closed_at), (LifecycleState.PUBLISHED, None))
        self.assertEqual(effective_status(form).status, "scheduled")
        actions = self.audit_actions(form)
        self.assertEqual(actions[-2:], [AuditAction.FORM_REOPENED, AuditAction.FORM_SCHEDULED])

    def test_a_stale_schedule_changes_nothing(self):
        form, _version = make_published_form(owner=self.owner)
        close(form, self.owner)
        type(form).objects.filter(pk=form.pk).update(opens_at=timezone.now() + timedelta(days=1))
        response = self.client.post(form_url("publish", form), {"draft_revision": form.draft_revision + 1})
        self.assertContains(response, "The draft changed after this page was opened.", status_code=400)
        form.refresh_from_db()
        self.assertEqual(form.lifecycle_state, LifecycleState.CLOSED)

    def test_a_draft_saved_meanwhile_is_not_published_unseen(self):
        form = make_form(owner=self.owner)
        opened_at = form.draft_revision
        save_draft(
            form,
            items=[*sample_items(), question("q_late")],
            settings={},
            expected_revision=opened_at,
            actor=self.owner,
        )
        response = self.client.post(form_url("publish", form), {"draft_revision": opened_at})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "The draft changed after this page was opened.", status_code=400)
        form.refresh_from_db()
        self.assertIsNone(form.published_version_id)

    def test_an_empty_draft_is_explained(self):
        form = make_form(owner=self.owner, items=[])
        response = self.client.post(form_url("publish", form), {"draft_revision": form.draft_revision})
        self.assertContains(response, "Add at least one question before publishing.", status_code=400)

    def test_edit_only_cannot_publish(self):
        form = make_form(owner=self.owner)
        self.login(grant(form, admin_user("Eve"), "edit"))
        self.assertEqual(self.client.post(form_url("publish", form), {"draft_revision": 1}).status_code, 403)
        form.refresh_from_db()
        self.assertEqual(form.lifecycle_state, LifecycleState.DRAFT)


class StateChangeTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, _version = make_published_form(owner=self.owner)

    def post(self, name):
        response = self.client.post(form_url(name, self.form))
        self.form.refresh_from_db()
        return response

    def test_close_reopen_archive_unarchive(self):
        self.client.get(form_url("close", self.form))
        self.form.refresh_from_db()
        self.assertEqual(self.form.lifecycle_state, LifecycleState.PUBLISHED)
        for name, state, action in (
            ("close", LifecycleState.CLOSED, AuditAction.FORM_CLOSED),
            ("reopen", LifecycleState.PUBLISHED, AuditAction.FORM_REOPENED),
            ("archive", LifecycleState.ARCHIVED, AuditAction.FORM_ARCHIVED),
            ("unarchive", LifecycleState.CLOSED, AuditAction.FORM_UNARCHIVED),
        ):
            with self.subTest(action=name):
                response = self.post(name)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(self.form.lifecycle_state, state)
                self.assertEqual(self.audit_actions(self.form)[-1], action)

    def test_impossible_transitions_show_no_button(self):
        page = self.client.get(form_url("reopen", self.form))
        self.assertContains(page, "Only a closed form can be reopened.")
        self.assertNotContains(page, "data-df-confirm-button")
        response = self.post("unarchive")
        self.assertContains(response, "Only an archived form can be unarchived.", status_code=400)
        self.assertEqual(self.form.lifecycle_state, LifecycleState.PUBLISHED)

    def test_reopen_after_the_deadline_is_explained(self):
        close(self.form, self.owner)
        type(self.form).objects.filter(pk=self.form.pk).update(closes_at=timezone.now() - timedelta(hours=1))
        response = self.post("reopen")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.form.lifecycle_state, LifecycleState.CLOSED)

    def test_archived_form_is_read_only_even_for_the_owner(self):
        self.post("archive")
        page = self.client.get(CHANGE.format(self.form.pk))
        self.assertEqual(
            [tool["name"] for tool in page.context["df_tools"]], ["unarchive", "duplicate", "export_design", "access"]
        )
        self.assertTrue(page.context["builder_read_only"])
        self.assertEqual(self.client.get(form_url("publish", self.form)).status_code, 200)
        response = self.post("publish")
        self.assertContains(response, "This form is archived.", status_code=400)

    def test_only_post_and_get(self):
        self.assertEqual(self.client.put(form_url("close", self.form)).status_code, 405)
