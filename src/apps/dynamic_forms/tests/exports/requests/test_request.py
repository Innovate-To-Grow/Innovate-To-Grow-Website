"""Requesting an export: capability checks, the frozen selection, the audit event and the queued job."""

from django.core.exceptions import PermissionDenied
from django.test import override_settings

from apps.core.models import BackgroundJob
from apps.dynamic_forms.access import set_grant
from apps.dynamic_forms.constants import AuditAction, ExportStatus, ResponseStatus
from apps.dynamic_forms.models import DynamicFormAuditEvent
from apps.dynamic_forms.services.exports.requests import (
    MAX_ACTIVE_PER_REQUESTER,
    clean_filter_summary,
    request_export,
)
from apps.dynamic_forms.services.exports.requests.frozen import NO_RESPONSES, NONE_EXPORTABLE, NOTHING_SELECTED
from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, respond
from apps.dynamic_forms.tests.helpers import make_admin, make_form, make_member, question


class RequestExportTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        self.version = publish_items(self.form, [question("q_title", "short_text", "Project title")])
        self.first = respond(self.form, self.version, {"q_title": "One"})
        self.second = respond(self.form, self.version, {"q_title": "Two"})
        self.draft = respond(self.form, self.version, {}, status=ResponseStatus.DRAFT, number=None, member=self.owner)

    @override_settings(BACKGROUND_JOBS_ENABLED=True)
    def test_all_freezes_the_submitted_responses_audits_and_queues_ids_only(self):
        export = self.export("xlsx")

        self.assertEqual(export.response_ids, [str(self.first.pk), str(self.second.pk)])
        self.assertEqual((export.status, export.total, export.scope, export.filter_summary), ("queued", 2, "all", {}))
        job = BackgroundJob.objects.get(dedupe_key=f"dynamic-form-export:{export.pk}")
        self.assertEqual(job.payload, {"export_id": str(export.pk)})
        event = DynamicFormAuditEvent.objects.get(action=AuditAction.EXPORT_REQUESTED)
        self.assertEqual((event.form_id, event.target_ref, event.actor_id), (self.form.pk, export.pk, self.owner.pk))
        self.assertEqual(event.details, {"format": "xlsx", "scope": "all", "responses": 2})

    def test_selected_ids_are_intersected_with_the_forms_submitted_responses(self):
        other_form = make_form(owner=self.owner, title="Other")
        other_version = publish_items(other_form, [question("q_title", "short_text", "T")])
        foreign = respond(other_form, other_version, {})

        export = self.export(
            "csv",
            scope="selected",
            response_ids=[
                str(self.second.pk),
                "junk",
                str(foreign.pk),
                str(self.draft.pk),
                str(self.first.pk),
                str(self.second.pk),
            ],
        )

        self.assertEqual(export.response_ids, [str(self.first.pk), str(self.second.pk)])
        self.assertEqual(self.export("csv", scope="selected", response_ids=str(self.first.pk)).total, 1)

    def test_filtered_keeps_a_small_filter_summary(self):
        summary = {"reviewed": "No", "nested": {"x": 1}, "dates": ["2026-12-01", {"a": 1}], "long": "x" * 500, "n": 3}

        export = self.export("csv", scope="filtered", response_ids=[str(self.first.pk)], filter_summary=summary)

        self.assertEqual(export.filter_summary, {"reviewed": "No", "dates": ["2026-12-01"], "long": "x" * 200, "n": 3})
        self.assertEqual(clean_filter_summary("nope"), {})
        # The list's search text may quote answers: only the fact that a search ran is kept.
        self.assertEqual(
            clean_filter_summary({"q": "jane@example.com", "reviewed": "No"}), {"search": "applied", "reviewed": "No"}
        )
        self.assertEqual(clean_filter_summary({"q": ""}), {"search": ""})
        self.assertEqual(len(clean_filter_summary({f"k{i}": i for i in range(50)})), 20)

    def test_capabilities_are_required(self):
        reader = make_admin(email="reader@example.com")
        set_grant(self.form, reader, ["view_responses"], granted_by=self.owner)
        with self.assertRaisesMessage(PermissionDenied, "permission to export"):
            self.export("csv", actor=reader)
        exporter = make_admin(email="exporter@example.com")
        set_grant(self.form, exporter, ["export_responses", "download_files"], granted_by=self.owner)
        for fmt in ("csv", "xlsx", "attachments_zip", "complete_zip"):  # exporting answers is a way of viewing them
            with self.assertRaisesMessage(PermissionDenied, "permission to export"):
                self.export(fmt, actor=exporter)
        set_grant(self.form, reader, ["view_responses", "export_responses"], granted_by=self.owner)
        self.assertEqual(self.export("xlsx", actor=reader).requested_by, reader)
        for fmt in ("attachments_zip", "complete_zip"):
            with self.assertRaisesMessage(PermissionDenied, "Download attachments"):
                self.export(fmt, actor=reader)
        with self.assertRaises(PermissionDenied):
            self.export("csv", actor=make_member(email="member@example.com"))

    def test_bad_requests_raise_safe_messages(self):
        with self.assertRaisesMessage(ValueError, "Choose an export format."):
            self.export("pdf")
        with self.assertRaisesMessage(ValueError, "Choose which responses"):
            self.export("csv", scope="everything")
        with self.assertRaisesMessage(ValueError, NOTHING_SELECTED):
            self.export("csv", scope="selected", response_ids=[])
        with self.assertRaisesMessage(ValueError, NONE_EXPORTABLE):
            self.export("csv", scope="selected", response_ids=[str(self.draft.pk)])
        empty = make_form(owner=self.owner, title="Empty")
        with self.assertRaisesMessage(ValueError, NO_RESPONSES):
            request_export(form=empty, actor=self.owner, fmt="csv", scope="all")

    def test_a_requester_may_have_only_a_few_exports_waiting(self):
        for _index in range(MAX_ACTIVE_PER_REQUESTER):
            self.export("csv")
        with self.assertRaisesMessage(ValueError, "Wait for one to finish"):
            self.export("csv")
        self.form.exports.update(status=ExportStatus.COMPLETED)
        self.assertEqual(self.export("csv").status, "queued")
