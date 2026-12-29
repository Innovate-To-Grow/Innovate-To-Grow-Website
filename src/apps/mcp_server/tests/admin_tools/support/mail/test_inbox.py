from unittest.mock import patch

from django.urls import reverse

from apps.mail.admin.inbox import helpers
from apps.mail.admin.inbox import services as api
from apps.mail.services.inbox import InboxListing
from apps.mail.services.inbox.reading import listing
from apps.mail.services.inbox.reading.accounts import GRAPH_ACCOUNT, IMAP_ACCOUNT, InboxAccount
from apps.mcp_server.tests.helpers import decide

from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args


class InboxTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.msg = {
            "uid": "10",
            "is_seen": False,
            "has_attachments": True,
            "account": "my-account",
            "account_address": "admin@example.org",
            "from_name": "Jen",
            "from_email": "jen@example.org",
            "subject": "Private subject",
            "text": "Private body",
            "html": "",
            "message_id": "header",
        }
        self.data = {"uid": "10", "account": "my-account"}
        self.reader = self.enterContext(patch.object(api, "fetch_inbox_message", return_value=self.msg))
        self.senders = self.enterContext(patch.object(api, "send_identities", return_value=[]))
        self.opt_in()

    def test_list_and_refresh_use_same_reader_and_show_the_subject(self):
        self.client.force_login(self.admin)
        page = InboxListing(messages=[self.msg, dict(self.msg, uid="11", is_seen=True, has_attachments=False)])
        with (
            patch.object(api, "connectable_accounts", return_value=([], [])),
            patch.object(api, "list_all_inbox_messages", return_value=page) as reader,
        ):
            response = self.client.get(reverse("admin:mail_inbox_fragment"))
            self.assertEqual(response.status_code, 200)
            expected = reader.call_args
            rows = response.context_data["inbox_messages"]
            result = self.inspect("inbox.list")
            self.assertEqual(reader.call_args, expected)
            self.assertEqual(result["messages"][0]["subject"], self.msg["subject"])
            self.assertNotIn(self.msg["text"], str(result))
            self.assertEqual(
                [(r["uid"], r["unread"], r["has_attachments"]) for r in result["messages"]],
                [(r["uid"], not r["is_seen"], r["has_attachments"]) for r in rows],
            )
            refreshed = self.apply("inbox.refresh", cursor="older")
            self.assertEqual(refreshed["messages"][0]["subject"], self.msg["subject"])
            self.assertTrue(reader.call_args.kwargs["force_refresh"])

    def test_oversized_page_resumes_after_the_last_visible_message(self):
        account = InboxAccount(self.msg["account"], GRAPH_ACCOUNT, self.msg["account_address"], "Graph")
        messages = [
            dict(self.msg, uid=str(i), subject="S" * 140, snippet="M" * 165, to=[{"email": account.address}])
            for i in range(115)
        ]

        def read(*, limit, cursor, **kwargs):
            start = api.paging.position(cursor, account).skip
            return messages[start : start + limit]

        with (
            patch.object(api, "connectable_accounts", return_value=([account], [])),
            patch.object(api, "list_inbox_messages", side_effect=read) as reader,
        ):
            first = self.apply("inbox.refresh", account=account.key, limit=100)
            self.assertLess(len(first["messages"]), 100)
            second = self.inspect("inbox.list", account=account.key, limit=100, cursor=first["cursor"])
            self.assertIsNone(second["cursor"])
            self.assertEqual(reader.call_count, 2)
            self.assertEqual([m["uid"] for m in first["messages"] + second["messages"]], [m["uid"] for m in messages])

    def test_shortened_merged_page_respects_imap_uid_order_and_exhausted_accounts(self):
        graph = InboxAccount("graph:a", GRAPH_ACCOUNT, "a@example.org", "Graph")
        imap = InboxAccount("imap:1", IMAP_ACCOUNT, "b@example.org", "Gmail")
        rows = [
            dict(self.msg, uid=str(uid), timestamp=date, account=account.key, subject="S" * 22_000)
            for account, uid, date in ((graph, 4, 4), (imap, 3, 2), (imap, 2, 3), (imap, 1, 1))
        ]

        def read(account, *args, start, **kwargs):
            return [m for m in rows if m["account"] == account.key and int(m["uid"]) < (start.before or 5)]

        accounts = ([graph, imap], [])
        with (
            patch.object(api, "connectable_accounts", return_value=accounts),
            patch.object(listing, "connectable_accounts", return_value=accounts),
            patch.object(listing, "_list_account", side_effect=read),
        ):
            first = self.inspect("inbox.list")
            self.assertEqual([m["uid"] for m in first["messages"]], ["4"])
            second = self.inspect("inbox.list", cursor=first["cursor"])
            self.assertEqual([m["uid"] for m in second["messages"]], ["2", "3"])
            last = self.inspect("inbox.list", cursor=second["cursor"])
            self.assertEqual([m["uid"] for m in last["messages"]], ["1"])
            self.assertIsNone(last["cursor"])

    def test_one_oversized_header_keeps_the_message_link(self):
        page = InboxListing(messages=[dict(self.msg, subject="S" * 70_000)])
        with (
            patch.object(api, "connectable_accounts", return_value=([], [])),
            patch.object(api, "list_all_inbox_messages", return_value=page),
        ):
            row = self.inspect("inbox.list")["messages"][0]
            self.assertIn("details_omitted", row)
            self.assertIn("admin_url", row)
            self.assertEqual(row["uid"], self.msg["uid"])

    def test_shortened_stale_page_keeps_its_position_and_rejects_missing_accounts(self):
        account = InboxAccount(self.msg["account"], GRAPH_ACCOUNT, self.msg["account_address"], "Graph")
        cursor = {account.key: "s30"}
        token = api.paging.encode(cursor)
        rows = [dict(self.msg, uid=str(i), subject="S" * 25_000) for i in range(3)]
        page = InboxListing(messages=rows, cursor=cursor, showing_stale=True)
        with (
            patch.object(api, "connectable_accounts", return_value=([account], [])) as accounts,
            patch.object(api, "list_all_inbox_messages", return_value=page),
        ):
            result = self.inspect("inbox.list", cursor=token)
            self.assertTrue(result["stale"])
            self.assertEqual(result["cursor"], token)
            accounts.return_value = ([], [])
            self.assertIn("accounts changed", self.fails(PREVIEW, args("inbox.list", cursor=token)))
            page.messages = [dict(self.msg, from_email="X" * 65_000)]
            self.assertIn("page too large", self.fails(PREVIEW, args("inbox.list")))

    def test_quoted_reply_matches_browser_arguments_at_the_transport_boundary(self):
        self.client.force_login(self.admin)
        values = {"reply_body": " Thank you! ", "cc_email": "support@example.org"}
        with patch.object(api, "send_reply", return_value="") as send:
            path = reverse("admin:mail_inbox_reply_fragment", args=[self.msg["uid"]])
            response = self.client.post(path + "?account=" + self.data["account"], values)
            self.assertTrue(response.json()["ok"])
            expected = send.call_args
            send.reset_mock()
            self.inspect("inbox.reply", **self.data, **values)
            send.assert_not_called()
            self.apply("inbox.reply", **self.data, **values)
            send.assert_called_once()
            self.assertEqual(send.call_args, expected)

    def test_detail_exposes_admin_text_and_keeps_assessment_and_error_outputs_scoped(self):
        detail = self.inspect("inbox.message", **self.data)
        self.assertIn("admin_url", detail)
        self.assertEqual(detail["subject"], self.msg["subject"])
        self.assertEqual(detail["body_text"], self.msg["text"])
        with patch.object(helpers, "cached_assessment", return_value={"risk_level": "high"}) as assess:
            self.assertNotIn(self.msg["text"], str(self.inspect("inbox.assess", **self.data)))
            assess.assert_not_called()
            self.assertEqual(self.apply("inbox.assess", **self.data)["risk_level"], "high")
        self.reader.side_effect = api.InboxError("Private server error")
        self.assertNotIn("Private", self.fails(PREVIEW, args("inbox.message", **self.data)))

    def test_quoted_reply_validation_and_revision_check(self):
        data = {**self.data, "reply_body": "OK"}
        for changes in ({"reply_body": " "}, {"cc_email": "bad"}, {"sender": "arbitrary"}):
            self.assertTrue(self.refused("inbox.reply", **{**data, **changes}))
        with patch.object(api, "send_reply", return_value="") as send:
            call = args("inbox.reply", **data)
            request = self.ok(EXECUTE, call)
            self.assertNotIn("Private", str(request))
            decide(request, self.admin)
            self.reader.return_value = dict(self.msg, text="Changed")
            self.assertIn("reviewed data changed", self.fails(EXECUTE, call))
            send.assert_not_called()
            self.reader.return_value = self.msg
            replacement = self.ok(EXECUTE, call)
            self.assertNotEqual(request["approval_id"], replacement["approval_id"])
            send.assert_not_called()
            decide(replacement, self.admin)
            self.assertEqual(self.ok(EXECUTE, call)["sent_to"], self.msg["from_email"])
            send.assert_called_once()
            self.assertEqual(send.call_args.kwargs["quoted_text"], self.msg["text"])
            send.return_value = "Reply failed"
            self.assertIn("Reply failed", self.approved_fails(EXECUTE, call))
            self.assertEqual(send.call_count, 2)
            # A transport failure might hide an accepted message. A repeat needs a fresh owner decision.
            review = self.ok(EXECUTE, call)
            self.assertEqual(review["status"], "approval_required")
            self.assertEqual(send.call_count, 2)
            decide(review, self.admin)
            send.side_effect = RuntimeError("provider timeout")
            self.assertIn("Check external effects", self.fails(EXECUTE, call))
            self.assertEqual(self.ok(EXECUTE, call)["status"], "approval_required")
            self.assertEqual(send.call_count, 3)
