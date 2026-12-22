import secrets

from django.urls import reverse

from apps.authn.models import Member
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.audit.snapshots import reload_rows
from apps.mcp_server.tests.audit.base import RollbackCase, new_call
from apps.mcp_server.tests.helpers import make_admin
from apps.projects.models import Semester

CHANGELIST = reverse("admin:mcp_server_mcpcalllog_changelist")


def _change_url(call):
    return reverse("admin:mcp_server_mcpcalllog_change", args=[call.pk])


def _rollback_url(call):
    return reverse("admin:mcp_server_mcpcalllog_roll_back_call", args=[call.pk])


class CallLogAdminTest(RollbackCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def _year_change(self, semester, year=2030):
        def mutate(obj):
            obj.year = year
            obj.save()

        return self.record_update(semester, mutate)

    def test_the_list_shows_badges_and_filters(self):
        new_call(self.connection, self.admin, tool="list_models", status="denied", reversibility="none")

        response = self.client.get(CHANGELIST)

        self.assertEqual(response.status_code, 200)
        for text in ("update_record", "list_models", "Denied", "Reversible", "No changes"):
            self.assertContains(response, text)
        response = self.client.get(CHANGELIST, {"status__exact": "denied"})
        self.assertEqual([call.tool for call in response.context["cl"].result_list], ["list_models"])

    def test_the_detail_page_shows_the_diff_with_secrets_hidden(self):
        plain_password = secrets.token_urlsafe(24)
        McpCallLog.objects.filter(pk=self.call.pk).update(
            arguments={"model": "authn.member", "data": {"password": plain_password}}, side_effects="Sent an email"
        )
        member = Member.objects.get(pk=make_admin("ada@example.com").pk)
        rows = [member]
        pending = self.ctx.begin_change("update", "authn.member", rows, object_pk=member.pk, object_repr=member)
        member.first_name = "Renamed"
        member.set_password(plain_password)
        member.save()
        self.ctx.finish_change(pending, reload_rows(rows))

        response = self.client.get(_change_url(self.call))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Renamed")
        self.assertContains(response, "(hidden)")
        self.assertContains(response, "Sent an email")
        self.assertNotContains(response, plain_password)
        self.assertNotContains(response, member.password)
        self.assertContains(response, _rollback_url(self.call))
        # Plain choice labels on the detail page, never a (label, color) tuple; a breadcrumb-safe title.
        self.assertNotContains(response, "(&#x27;")
        self.assertContains(response, "Call to update_record")

    def test_a_call_without_changes_offers_no_rollback(self):
        call = new_call(self.connection, self.admin, tool="get_record", reversibility="none")

        response = self.client.get(_change_url(call))

        self.assertContains(response, "This call changed no database rows.")
        self.assertNotContains(response, _rollback_url(call))

    def test_the_bulk_rollback_skips_what_it_cannot_undo(self):
        semester = self.semester()
        self._year_change(semester)
        blocked = new_call(self.connection, self.admin, tool="send_mail", reversibility="irreversible")
        conflicting = new_call(self.connection, self.admin, tool="edit_again")
        other = self.semester(year=2010)
        self.ctx.call = conflicting
        self._year_change(other, 2011)
        Semester.objects.filter(pk=other.pk).update(is_published=True)

        response = self.client.post(
            CHANGELIST,
            {"action": "roll_back_selected", "_selected_action": [self.call.pk, blocked.pk, conflicting.pk]},
            follow=True,
        )

        self.assertContains(response, "Rolled back 1 call(s).")
        self.assertContains(response, "send_mail at")
        self.assertContains(response, "edit_again at")
        self.assertContains(response, "later changes conflict")
        semester.refresh_from_db()
        self.assertEqual(semester.year, 2024)

    def test_the_bulk_rollback_with_nothing_done(self):
        blocked = new_call(self.connection, self.admin, tool="send_mail", reversibility="irreversible")

        response = self.client.post(
            CHANGELIST, {"action": "roll_back_selected", "_selected_action": [blocked.pk]}, follow=True
        )

        self.assertNotContains(response, "call(s).")
        self.assertContains(response, "Skipped")

    def test_the_bulk_rollback_with_everything_done(self):
        self._year_change(self.semester())

        response = self.client.post(
            CHANGELIST, {"action": "roll_back_selected", "_selected_action": [self.call.pk]}, follow=True
        )

        self.assertContains(response, "Rolled back 1 call(s).")
        self.assertNotContains(response, "Skipped")
