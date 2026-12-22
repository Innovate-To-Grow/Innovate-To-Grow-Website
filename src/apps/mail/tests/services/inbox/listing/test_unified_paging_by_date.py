"""Unified "Load older": an IMAP message whose Date is older than its UID order is still listed exactly once."""

import random
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.mail.services.inbox.reading import listing
from apps.mail.services.inbox.reading.accounts import InboxAccount

IMAP = InboxAccount(key="imap:1", kind="imap", address="desk@example.com", source="imap.example.com")
GRAPH = InboxAccount(key="graph:i2g@example.org", kind="graph", address="i2g@example.org", source="Microsoft Graph")


def _fake(imap_mail, graph_mail):
    def list_account(account, limit, mailbox, *, folder, force_refresh, start):
        if account.is_graph:
            rows = sorted(graph_mail, key=lambda item: -item[1])[start.skip : start.skip + limit]
            return [{"uid": uid, "timestamp": float(ts)} for uid, ts in rows]
        uids = sorted((uid for uid in imap_mail if start.before is None or uid < start.before), reverse=True)[:limit]
        return [{"uid": str(uid), "timestamp": float(imap_mail[uid])} for uid in uids]

    return list_account


def _walk(imap_mail, graph_mail, limit):
    shown, cursor = [], {}
    with (
        patch.object(listing, "connectable_accounts", return_value=([IMAP, GRAPH], [])),
        patch.object(listing, "_list_account", side_effect=_fake(imap_mail, graph_mail)),
    ):
        for _ in range(60):
            page = listing.list_all_inbox_messages(limit=limit, cursor=cursor)
            shown += [message["uid"] for message in page.messages]
            cursor = page.cursor
            if not page.has_older:
                break
    return shown


class UnifiedPagingTests(SimpleTestCase):
    def test_late_arrival_with_old_date_is_listed(self):
        imap = {101: 9 * 3600, 100: 10 * 3600, 99: 7 * 3600, 98: 6 * 3600}
        graph = [("g1", 9.5 * 3600), ("g2", 8 * 3600), ("g3", 5 * 3600), ("g4", 4 * 3600)]
        shown = _walk(imap, graph, 2)
        self.assertCountEqual(shown, ["101", "100", "99", "98", "g1", "g2", "g3", "g4"])

    def test_every_message_once_for_shuffled_dates(self):
        rng = random.Random(7)
        for _ in range(40):
            dates = rng.sample(range(1, 1000), 14)
            imap = {uid: dates[i] for i, uid in enumerate(range(100, 108))}
            graph = [(f"g{i}", dates[8 + i]) for i in range(6)]
            for limit in (2, 3, 5):
                shown = _walk(imap, graph, limit)
                self.assertCountEqual(shown, [str(u) for u in imap] + [g for g, _ in graph])
