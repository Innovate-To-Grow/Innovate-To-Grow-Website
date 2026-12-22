"""A response's page: answers as submitted with retired questions marked, the deleted-page marker, signed file
links by capability, and notes / reviewed editable (and audited) with review_responses only."""

from apps.dynamic_forms.constants import AuditAction, ScanStatus, SourceKind
from apps.dynamic_forms.services.lifecycle import save_draft
from apps.dynamic_forms.tests.helpers import make_published_form, publish_form, sample_items

from ..support import AdminCase, admin_user, attach, file_items, grant, respond, response_url


class ResponseDetailTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = make_published_form(owner=self.owner, items=file_items())
        self.response = respond(
            self.form,
            self.version,
            {"q_title": "Solar canopy", "q_summary": "Shade for the quad", "q_email": "ada@example.com"},
            source_kind=SourceKind.PAGE,
            source_route="/apply",
            source_title="Apply",
        )
        self.upload = attach(self.response)
        self.url = response_url("change", self.response.pk)

    def test_answers_are_shown_with_retired_questions_marked(self):
        save_draft(
            self.form,
            items=sample_items()[:2],
            settings={},
            expected_revision=self.form.draft_revision,
            actor=self.owner,
        )
        self.form.refresh_from_db()
        publish_form(self.form, self.owner)
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        rows = {row["id"]: row for row in page.context["answer_rows"]}
        self.assertFalse(rows["q_title"]["retired"])
        self.assertTrue(rows["q_summary"]["retired"])
        self.assertTrue(rows["q_email"]["retired"])
        self.assertContains(page, "Shade for the quad")
        self.assertContains(page, "Retired: this question is no longer in the form.")
        self.assertEqual(rows["q_email"]["verification"], "Not verified")
        self.assertNotContains(page, '"format"')

    def test_deleted_source_page_is_marked(self):
        page = self.client.get(self.url)
        self.assertContains(page, "Apply (/apply) — deleted page")
        self.assertContains(page, "The page this was submitted from has been deleted.")

    def test_file_links_follow_the_capabilities(self):
        page = self.client.get(self.url)
        files = page.context["answer_rows"][-1]["files"]
        self.assertIn("?t=", files[0]["download_url"])
        self.assertIn("inline=1", files[0]["inline_url"])
        self.assertIn(f"attachments/{self.upload.pk}/quarantine/", files[0]["action_url"])
        reader = grant(self.form, admin_user("Rob"), "view_responses")
        self.login(reader)
        files = self.client.get(self.url).context["answer_rows"][-1]["files"]
        self.assertNotIn("download_url", files[0])
        self.assertNotIn("action_url", files[0])

    def test_quarantined_files_have_no_download_link(self):
        type(self.upload).objects.filter(pk=self.upload.pk).update(
            scan_status=ScanStatus.QUARANTINED, quarantine_reason="Looks odd"
        )
        files = self.client.get(self.url).context["answer_rows"][-1]["files"]
        self.assertTrue(files[0]["quarantined"])
        self.assertNotIn("download_url", files[0])
        self.assertIn("/release/", files[0]["action_url"])

    def test_notes_and_reviewed_are_saved_and_audited(self):
        response = self.client.post(self.url, {"reviewed": "on", "internal_notes": "Strong team", "_continue": "1"})
        self.assertEqual(response.status_code, 302)
        self.response.refresh_from_db()
        self.assertTrue(self.response.reviewed)
        self.assertEqual((self.response.reviewed_by, self.response.internal_notes), (self.owner, "Strong team"))
        self.assertIsNotNone(self.response.reviewed_at)
        actions = self.audit_actions(self.form)
        self.assertIn(AuditAction.RESPONSE_REVIEWED, actions)
        self.assertIn(AuditAction.RESPONSE_NOTES_CHANGED, actions)
        self.client.post(self.url, {"internal_notes": "Strong team", "_continue": "1"})
        self.response.refresh_from_db()
        self.assertEqual((self.response.reviewed, self.response.reviewed_by), (False, None))

    def test_view_only_without_review_responses(self):
        reader = grant(self.form, admin_user("Viv"), "view_responses")
        self.login(reader)
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="internal_notes"')
        self.assertEqual(self.client.post(self.url, {"internal_notes": "x"}).status_code, 403)
        self.response.refresh_from_db()
        self.assertEqual(self.response.internal_notes, "")

    def test_no_add_and_no_history_leak(self):
        self.assertEqual(self.client.get(response_url("add")).status_code, 403)
        self.login(admin_user("Hugo"))
        history = self.client.get(response_url("history", self.response.pk))
        self.assertEqual(history.status_code, 302)  # not in the user's responses: treated as missing
        self.assertNotIn(str(self.response.pk), history["Location"])
