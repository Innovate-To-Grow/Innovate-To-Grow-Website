"""Selected file downloads must match the changelist, including current related values."""

from urllib.parse import urlsplit

from django.urls import reverse

from apps.cms.models import CMSPage
from apps.core.models import GoogleCredentialConfig
from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket

from .. import decide, make_semester
from ..workflows import EXECUTE, WorkflowTests, args


class FilteredExportTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.name = "projects.Semester.export"
        self.fields = {"format": "json", "columns": ["year"]}

    def path(self, name, **params):
        return urlsplit(self.apply(name, **params)["admin_url"]).path

    def test_column_export_matches_the_signed_in_sorted_filtered_list(self):
        first, second = make_semester(2024, is_published=True), make_semester(2025, is_published=True)
        make_semester(2026, is_published=False)
        page = reverse("admin:projects_semester_changelist") + "?is_published__exact=1&o=2"
        response = self.client.post(
            page,
            {
                "action": "export_data",
                "select_across": "1",
                "_selected_action": [str(first.pk)],
                "export_confirm": "1",
                "export_format": "json",
                "export_fields": ["year"],
            },
        )
        expected = [{"year": 2024}, {"year": 2025}]
        self.assertEqual(response.json(), expected)
        params = {**self.fields, "filters": {"is_published": True}, "ordering": ["year"]}
        path = self.path(self.name, **params)
        self.assertEqual(self.client.get(path).json(), expected)
        ids = [str(first.pk), str(second.pk)]
        path = self.path(self.name, **self.fields, pks=ids, ordering=["-year"])
        self.assertEqual(self.client.get(path).json(), expected[::-1])
        self.assertIn("Give pks", self.refused(self.name, **params, pks=ids))
        self.assertIn("Give pks", self.refused(self.name, **params, all=True))
        self.assertTrue(self.refused(self.name, **self.fields, filters={"project__title": "hidden"}))
        self.assertTrue(self.refused(self.name, **self.fields, admin_filters={"not_allowed": "true"}))

    def test_selection_cannot_grow_after_approval_or_download_authorization(self):
        params = {**self.fields, "filters": {"year__gte": 2025}}
        make_semester(2025)
        decide(self.ok(EXECUTE, args(self.name, **params)), self.admin)
        make_semester(2026)
        self.assertIn("changed", self.refused(self.name, **params))
        path = self.path(self.name, **params)
        make_semester(2027)
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_protected_and_page_lists_keep_their_own_filters(self):
        GoogleCredentialConfig.objects.create(name="First", is_active=False)
        GoogleCredentialConfig.objects.create(name="Second", is_active=False)
        operation = "core.GoogleCredentialConfig.export"
        params = {"format": "json", "columns": ["name"]}
        path = self.path(operation, **params, filters={"name": "First"})
        self.assertEqual(self.client.get(path).json(), [{"name": "First"}])
        self.assertIn("private field", self.refused(operation, **params, filters={"credentials_json": "secret"}))
        self.assertTrue(self.refused(operation, **params, filters={"name__regex": "ignored"}))
        CMSPage.objects.create(title="Sunrise", route="/intro", slug="intro", status="draft")
        CMSPage.objects.create(title="Sunset", route="/exit", slug="exit", status="published")
        selection = {"query": "sun", "status": "draft"}
        path = self.path("cms.CMSPage.export", format="json", columns=["title"], **selection)
        self.assertEqual(self.client.get(path).json(), [{"title": "Sunrise"}])
        self.assertEqual(self.inspect("cms.export", **selection)["rows"], 1)
        self.assertTrue(self.refused("cms.export", query="  "))

    def test_changes_to_related_exported_values_invalidate_file(self):
        event = make_event()
        member = make_member()
        row = make_registration(member, event, make_ticket(event))
        params = {"format": "json", "columns": ["member_primary_email"], "pks": [str(row.pk)]}
        path = self.path("event.EventRegistration.export", **params)
        self.assertEqual(self.client.get(path).json(), [{"member_primary_email": "test@example.com"}])
        member.contact_emails.update(email_address="changed@example.org")
        self.assertEqual(self.client.get(path).status_code, 404)
