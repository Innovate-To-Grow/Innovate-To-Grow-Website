"""Rolling back deletes: many-to-many links, rows the delete only changed (SET_NULL), rows it never keeps
(credentials, MCP data), and restored links to rows deleted since the call."""

import json

from django.core import serializers
from django.core.serializers.json import DjangoJSONEncoder

from apps.cms.models import CMSAsset, Sponsor
from apps.mail.models import EmailCampaign
from apps.mcp_server.models import McpChange, McpConnection
from apps.mcp_server.services.audit.display import describe_change, rollback_plan
from apps.mcp_server.services.audit.policies import LEFT_OUT_NOTE
from apps.mcp_server.services.audit.rollback import RollbackError, rollback_call
from apps.mcp_server.services.audit.snapshots import SET_BY_DELETE
from apps.mcp_server.tests.helpers import make_admin, make_connection, make_token
from apps.projects.models import Project

from .base import RollbackCase


class DeleteManyToManyTest(RollbackCase):
    def test_a_deleted_row_gets_its_links_back_once(self):
        first, second = make_admin("first@example.com"), make_admin("second@example.com")
        campaign = EmailCampaign.objects.create(subject="Hello")
        campaign.selected_members.set([first, second])
        pk = campaign.pk
        change = self.record_delete(campaign)
        self.assertIn("mail.emailcampaign_selected_members", [record["model"] for record in change.before])

        result = rollback_call(self.call, actor=self.admin)

        self.assertTrue(result["rolled_back"])
        self.assertEqual(set(EmailCampaign.objects.get(pk=pk).selected_members.all()), {first, second})

    def test_a_deleted_member_is_linked_back_from_the_other_side(self):
        member = make_admin("linked@example.com")
        campaign = EmailCampaign.objects.create(subject="Hello")
        campaign.selected_members.set([member])
        pk = member.pk
        self.record_delete(member)

        rollback_call(self.call, actor=self.admin)

        self.assertEqual([row.pk for row in campaign.selected_members.all()], [pk])


class DeleteSetNullTest(RollbackCase):
    def setUp(self):
        super().setUp()
        self.asset = CMSAsset.objects.create(name="Logo", file="cms/assets/logo.svg")
        self.asset_pk = self.asset.pk
        self.sponsor = Sponsor.objects.create(name="Acme", logo=self.asset)

    def test_a_row_the_delete_cleared_gets_its_link_back(self):
        change = self.record_delete(self.asset)
        kept = [record for record in change.before if record["model"] == "cms.sponsor"]
        self.assertEqual(kept[0][SET_BY_DELETE], {"logo": None})
        self.sponsor.refresh_from_db()
        self.assertIsNone(self.sponsor.logo_id)
        actions = {row["model"]: row["action"] for row in describe_change(change)}
        self.assertEqual(actions, {"cms.cmsasset": "deleted", "cms.sponsor": "updated"})
        self.assertEqual({step["undo"] for step in rollback_plan([change])}, {"recreate", "restore"})

        result = rollback_call(self.call, actor=self.admin)

        self.assertEqual(result["conflicts"], [])
        self.sponsor.refresh_from_db()
        self.assertEqual(self.sponsor.logo_id, self.asset_pk)
        self.assertEqual([step["action"] for step in result["restored"]], ["recreated", "restored"])

    def test_a_later_edit_of_the_cleared_row_is_a_conflict(self):
        self.record_delete(self.asset)
        Sponsor.objects.filter(pk=self.sponsor.pk).update(name="Renamed")

        result = rollback_call(self.call, actor=self.admin)

        self.assertFalse(result["rolled_back"])
        self.assertEqual([(c["model"], c["fields"]) for c in result["conflicts"]], [("cms.sponsor", ["name"])])


class DeleteLeavesOutCredentialsTest(RollbackCase):
    def test_mcp_rows_are_left_out_and_the_call_is_partial(self):
        member = make_admin("owner@example.com")
        connection = make_connection(member, revoked_by=member)
        make_token(connection)
        pk = member.pk

        change = self.record_delete(member)

        models = {record["model"] for record in change.before}
        self.assertIn("authn.member", models)
        self.assertFalse({"mcp_server.mcpconnection", "mcp_server.mcpaccesstoken"} & models)
        self.assertTrue(self.ctx.partial)
        self.assertIn("mcp_server.mcpaccesstoken, mcp_server.mcpconnection", self.ctx.side_effects[0])
        self.assertTrue(self.ctx.side_effects[0].startswith(LEFT_OUT_NOTE.split("{")[0]))

        result = rollback_call(self.call, actor=self.admin)

        self.assertTrue(result["rolled_back"])
        self.assertTrue(type(member).objects.filter(pk=pk).exists())
        self.assertFalse(McpConnection.objects.filter(pk=connection.pk).exists())

    def test_a_credential_row_is_never_snapshotted_nor_written_back(self):
        member = make_admin("owner@example.com")
        connection = make_connection(member)
        # What a snapshot taken before rows were left out could hold.
        older = json.loads(json.dumps(serializers.serialize("python", [connection]), cls=DjangoJSONEncoder))
        pending = self.ctx.begin_change("delete", "mcp_server.mcpconnection", [connection], object_pk=connection.pk)
        connection.delete()
        change = self.ctx.finish_change(pending, [])
        self.assertEqual(change.before, [])

        McpChange.objects.filter(pk=change.pk).update(before=older)
        with self.assertRaisesMessage(RollbackError, "never writes"):
            rollback_call(self.call, actor=self.admin)
        self.assertFalse(McpConnection.objects.filter(pk=connection.pk).exists())

    def test_an_unchanged_credential_row_in_an_older_snapshot_is_skipped(self):
        semester = self.semester()

        def mutate(obj):
            obj.year = 2031
            obj.save()

        change = self.record_update(semester, mutate, extra_rows=[self.connection])
        self.assertEqual([record["model"] for record in change.before], ["projects.semester"])
        older = json.loads(json.dumps(serializers.serialize("python", [self.connection]), cls=DjangoJSONEncoder))
        McpChange.objects.filter(pk=change.pk).update(before=[*change.before, *older], after=[*change.after, *older])

        self.assertTrue(rollback_call(self.call, actor=self.admin)["rolled_back"])
        semester.refresh_from_db()
        self.assertEqual(semester.year, 2024)


class RestoredLinkToDeletedRowTest(RollbackCase):
    def test_a_link_to_a_row_deleted_since_the_call_is_refused(self):
        old, new = self.semester(2024), self.semester(2025)
        project = self.project(old)

        def move(obj):
            obj.semester = new
            obj.save()

        self.record_update(project, move)
        old.delete()

        with self.assertRaisesMessage(RollbackError, "points at a row deleted since the call"):
            rollback_call(self.call, actor=self.admin)
        self.assertEqual(Project.objects.get(pk=project.pk).semester_id, new.pk)
        self.call.refresh_from_db()
        self.assertIsNone(self.call.rolled_back_at)
