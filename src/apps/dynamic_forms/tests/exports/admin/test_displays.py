"""Small display and parsing helpers of the export admin."""

import datetime
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.admin import site
from django.http import Http404, QueryDict
from django.test import RequestFactory, SimpleTestCase
from django.utils import timezone

from apps.dynamic_forms.admin.exports import displays, views
from apps.dynamic_forms.admin.exports.forms import MAX_RESPONSE_IDS, parse_filter_summary, posted_response_ids
from apps.dynamic_forms.models import DynamicFormExport
from apps.dynamic_forms.services.exports import ExportNotFound

from .cases import ExportAdminCase


def export(**fields):
    defaults = {"status": "completed", "file": "x", "expires_at": None, "format": "csv", "error": "", "processed": 3}
    values = {"total": 3, **defaults, **fields}
    labels = {"running": "Running", "completed": "Completed", "failed": "Failed", "queued": "Queued"}
    return SimpleNamespace(**values, get_status_display=lambda: labels[values["status"]])


class DisplayTests(SimpleTestCase):
    def test_singular_response_and_byte_counts(self):
        running = export(status="running", processed=0, total=1)
        self.assertEqual(displays.status_text(running), "Running — 0 of 1 response")
        self.assertEqual(displays.status_text(export(processed=1)), "Completed — 1 response")
        self.assertEqual(displays.size_text(1), "1 byte")

    def test_status_and_size_text(self):
        self.assertEqual(displays.status_text(export(status="running", processed=1)), "Running — 1 of 3 responses")
        self.assertEqual(displays.status_text(export()), "Completed — 3 responses")
        self.assertEqual(displays.status_text(export(status="failed", error="Nope.")), "Failed: Nope.")
        self.assertEqual(displays.status_text(export(status="queued")), "Queued")
        retrying = export(status="queued", error="It will be retried automatically.")
        self.assertEqual(displays.status_text(retrying), "Queued: It will be retried automatically.")
        widget = str(displays.status_widget(SimpleNamespace(**vars(export(status="running")), pk=uuid.uuid4())))
        self.assertIn('aria-live="polite"', widget)
        self.assertIn('aria-label="Export progress"', widget)
        self.assertEqual(displays.size_text(512), "512 bytes")
        self.assertEqual(displays.size_text(2048), "2.0 KB")
        self.assertEqual(displays.size_text(5 * 1024**3), "5.0 GB")
        self.assertEqual(displays.size_text(9 * 1024**4), "9216.0 GB")

    def test_download_allowed(self):
        past = timezone.now() - datetime.timedelta(seconds=1)
        self.assertTrue(displays.download_allowed(export()))
        self.assertFalse(displays.download_allowed(export(file="")))
        self.assertFalse(displays.download_allowed(export(expires_at=past)))
        self.assertFalse(displays.download_allowed(export(format="complete_zip")))
        self.assertTrue(displays.download_allowed(export(format="complete_zip", **{displays.FILES_FLAG: True})))

    def test_omissions_and_selection(self):
        selected = SimpleNamespace(total=1, scope="selected", get_scope_display=lambda: "Selected responses")
        self.assertEqual(displays.selection_text(selected), "1 selected response")
        self.assertEqual(displays.selection_text(SimpleNamespace(total=2, scope="all")), "All 2 submitted responses")
        self.assertEqual(displays.omissions_text(SimpleNamespace(omissions=None)), "None")
        self.assertEqual(
            displays.omissions_text(SimpleNamespace(omissions=[{}])),
            "1 file not included (see Omissions.txt in the archive)",
        )

    def test_posted_ids_and_filter_summary(self):
        data = QueryDict(mutable=True)
        data.setlist("response_ids", ["a, b", "a"])
        data.setlist("_selected_action", [" c "])
        self.assertEqual(posted_response_ids(data), ["a", "b", "c"])
        many = QueryDict(mutable=True)
        many.setlist("response_ids", [" ".join(str(i) for i in range(MAX_RESPONSE_IDS + 5))])
        # One past the limit is read, so the page can refuse the selection instead of cutting it short.
        self.assertEqual(len(posted_response_ids(many)), MAX_RESPONSE_IDS + 1)
        exact = QueryDict(mutable=True)
        exact.setlist("response_ids", [str(i) for i in range(MAX_RESPONSE_IDS)])
        self.assertEqual(len(posted_response_ids(exact)), MAX_RESPONSE_IDS)
        self.assertEqual(parse_filter_summary({"a": 1}), {"a": 1})
        self.assertEqual(parse_filter_summary('{"a": 1}'), {"a": 1})
        for raw in (None, "", "   ", "[1]", "{bad", "x" * 6000):
            self.assertEqual(parse_filter_summary(raw), {})


class ViewEdgeTests(ExportAdminCase):
    def test_a_non_admin_sees_no_exports_and_a_vanished_export_is_not_found(self):
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(is_authenticated=True, is_active=True, is_staff=False, pk=None)
        self.assertFalse(site._registry[DynamicFormExport].get_queryset(request).exists())
        created = self.export("csv")
        request.user = self.owner
        with patch.object(views, "check_download", side_effect=ExportNotFound), self.assertRaises(Http404):
            views.download_view(request, created.pk)
        with self.assertRaises(Http404):
            views.own_export(request, "not-a-uuid")
