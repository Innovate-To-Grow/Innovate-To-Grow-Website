from django.urls import reverse

from apps.mcp_server.models import McpChange
from apps.mcp_server.tests.audit.base import RollbackCase, new_call
from apps.projects.models import Semester


def _url(call):
    return reverse("admin:mcp_server_mcpcalllog_roll_back_call", args=[call.pk])


class RollbackViewTest(RollbackCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.semester_row = self.semester()

        def mutate(obj):
            obj.year = 2030
            obj.save()

        self.record_update(self.semester_row, mutate)

    def test_get_shows_the_plan_and_changes_nothing(self):
        response = self.client.get(_url(self.call))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="rollback-plan"')
        self.assertContains(response, "Restore projects.semester")
        self.assertNotContains(response, 'id="rollback-conflicts"')
        self.semester_row.refresh_from_db()
        self.assertEqual(self.semester_row.year, 2030)

    def test_post_rolls_back(self):
        response = self.client.post(_url(self.call))

        self.assertRedirects(response, reverse("admin:mcp_server_mcpcalllog_change", args=[self.call.pk]))
        self.semester_row.refresh_from_db()
        self.assertEqual(self.semester_row.year, 2024)

    def test_conflicts_need_the_overwrite_box(self):
        Semester.objects.filter(pk=self.semester_row.pk).update(is_published=True)

        response = self.client.get(_url(self.call))
        self.assertContains(response, 'id="rollback-conflicts"')
        self.assertContains(response, "is_published")
        self.assertContains(response, 'name="force"')

        response = self.client.post(_url(self.call))
        self.assertRedirects(response, _url(self.call), fetch_redirect_response=False)
        self.semester_row.refresh_from_db()
        self.assertEqual(self.semester_row.year, 2030)

        self.client.post(_url(self.call), {"force": "on"})
        self.semester_row.refresh_from_db()
        self.assertEqual((self.semester_row.year, self.semester_row.is_published), (2024, False))

    def test_a_refused_call_explains_itself(self):
        self.client.post(_url(self.call))

        response = self.client.get(_url(self.call))
        self.assertContains(response, 'id="rollback-refused"')
        self.assertContains(response, "already rolled back")

        response = self.client.post(_url(self.call), follow=True)
        self.assertContains(response, "Not rolled back: This call was already rolled back.")

    def test_a_broken_snapshot_shows_the_error(self):
        McpChange.objects.create(
            call=self.call, operation="update", model_label="gone.model", after=[{"model": "gone.model", "pk": "1"}]
        )

        response = self.client.get(_url(self.call))

        self.assertContains(response, 'id="rollback-error"')

    def test_unknown_calls_and_methods(self):
        missing = new_call(self.connection, self.admin)
        missing_url = _url(missing)
        missing.delete()

        self.assertEqual(self.client.get(missing_url).status_code, 404)
        self.assertEqual(self.client.put(_url(self.call)).status_code, 405)
