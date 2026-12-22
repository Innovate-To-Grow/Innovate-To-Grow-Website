"""Bulk actions: mark reviewed / not reviewed (audited, only with review_responses), Export… (selected or, with
"select all", filtered; never the search text in the summary) and the actions offered per capability."""

import json

from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME

from apps.dynamic_forms.constants import AuditAction, ResponseStatus
from apps.dynamic_forms.tests.helpers import make_published_form

from ..support import AdminCase, admin_user, grant, respond

LIST = "/admin/dynamic_forms/dynamicformresponse/"


class BulkActionTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, version = make_published_form(owner=self.owner)
        self.first = respond(self.form, version, {"q_title": "One"})
        self.second = respond(self.form, version, {"q_title": "Two"})
        self.other_form, other_version = make_published_form(owner=self.owner)
        self.other = respond(self.other_form, other_version, {"q_title": "Three"})

    def act(self, action, responses, query="", **extra):
        data = {"action": action, ACTION_CHECKBOX_NAME: [str(r.pk) for r in responses], "index": "0", **extra}
        return self.client.post(f"{LIST}{query}", data)

    def test_mark_reviewed_and_unreviewed(self):
        self.act("mark_reviewed", [self.first, self.second])
        self.first.refresh_from_db()
        self.assertTrue(self.first.reviewed)
        self.assertEqual(self.first.reviewed_by, self.owner)
        self.assertEqual(self.audit_actions(self.form).count(AuditAction.RESPONSE_REVIEWED), 2)
        self.act("mark_unreviewed", [self.first])
        self.first.refresh_from_db()
        self.assertEqual((self.first.reviewed, self.first.reviewed_at), (False, None))

    def test_drafts_are_never_marked_reviewed(self):
        version = self.first.version
        draft = respond(self.form, version, {"q_title": "Half"}, status=ResponseStatus.DRAFT, member=self.owner)
        self.act("mark_reviewed", [draft, self.first], query="?status=draft")
        draft.refresh_from_db()
        self.assertFalse(draft.reviewed)

    def test_rows_without_review_responses_are_skipped(self):
        reviewer = admin_user("Rex")
        grant(self.form, reviewer, "view_responses", "review_responses")
        grant(self.other_form, reviewer, "view_responses")
        self.login(reviewer)
        response = self.act("mark_reviewed", [self.first, self.other])
        self.assertIn("1 selected response(s) were skipped", " ".join(self.messages_of(response)))
        self.other.refresh_from_db()
        self.assertFalse(self.other.reviewed)

    def test_export_selected_renders_the_format_choice(self):
        page = self.act("export_responses", [self.first], query=f"?form__id__exact={self.form.pk}")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context["scope"], "selected")
        self.assertEqual(page.context["response_ids"], [str(self.first.pk)])
        self.assertEqual(page.context["filter_summary"], "")
        self.assertContains(page, 'action="/admin/dynamic_forms/dynamicformexport/request/"')
        self.assertContains(page, 'value="complete_zip"')

    def test_select_across_exports_the_filtered_rows(self):
        query = f"?form__id__exact={self.form.pk}&q=no+such+answer"
        empty = self.act("export_responses", [self.first], query=query, select_across="1")
        self.assertEqual(empty.status_code, 302)  # the search matched nothing: nothing to export
        self.assertIn("none were selected", " ".join(self.messages_of(empty)))
        page = self.act("export_responses", [self.first], query=f"?form__id__exact={self.form.pk}", select_across="1")
        self.assertEqual(page.context["scope"], "filtered")
        self.assertEqual(set(page.context["response_ids"]), {str(self.first.pk), str(self.second.pk)})
        summary = json.loads(page.context["filter_summary"])
        self.assertEqual(summary, {"form__id__exact": str(self.form.pk)})

    def test_filter_summary_keeps_only_the_list_filters(self):
        query = f"?form__id__exact={self.form.pk}&answers__icontains=One&status={'s' * 400}&o=1"
        page = self.act("export_responses", [self.first], query=query, select_across="1")
        self.assertEqual(page.context["response_ids"], [str(self.first.pk)])
        summary = json.loads(page.context["filter_summary"])
        self.assertEqual(set(summary), {"form__id__exact", "status", "other_filters"})
        self.assertEqual((len(summary["status"]), summary["other_filters"]), (200, "applied"))
        self.assertNotIn("One", page.context["filter_summary"])

    def test_filter_summary_never_holds_the_search_text(self):
        query = f"?form__id__exact={self.form.pk}&q=One"
        page = self.act("export_responses", [self.first], query=query, select_across="1")
        summary = page.context["filter_summary"]
        self.assertNotIn("One", summary)
        self.assertEqual(json.loads(summary)["search"], "applied")

    def test_export_needs_one_form_and_the_capability(self):
        response = self.act("export_responses", [self.first, self.other])
        self.assertEqual(response.status_code, 302)
        self.assertIn("Select responses of one form", " ".join(self.messages_of(response)))
        reader = grant(self.form, admin_user("Rue"), "view_responses", "review_responses")
        self.login(reader)
        page = self.client.get(LIST)
        actions = [name for name, _label in page.context["action_form"].fields["action"].choices]
        self.assertIn("mark_reviewed", actions)
        self.assertNotIn("export_responses", actions)
        self.assertNotIn("delete_selected_responses", actions)
        self.assertNotIn("export_data", actions)

    def test_export_needs_view_responses_on_the_same_form(self):
        split = admin_user("Sol")
        grant(self.form, split, "view_responses", "review_responses")
        grant(self.other_form, split, "export_responses")
        self.login(split)
        page = self.client.get(LIST)
        actions = [name for name, _label in page.context["action_form"].fields["action"].choices]
        self.assertNotIn("export_responses", actions)
        response = self.act("export_responses", [self.first])
        self.assertEqual(response.status_code, 302)  # an action that is not offered is refused by the changelist
