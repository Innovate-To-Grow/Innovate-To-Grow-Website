"""``flush_expired_tokens``: expired refresh tokens go with their blacklist entries; every live token stays."""

from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.db import transaction
from django.db.models.query import QuerySet
from django.test import TestCase
from django.utils import timezone
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authn.services.account.session_revocation import flush_expired_tokens
from apps.authn.tests.helpers import create_test_member

DAY = timedelta(days=1)


class FlushExpiredTokensTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.member = create_test_member("flush-owner@example.com")

    def issue(self, expires_in, *, blacklisted=False, orphan=False):
        """An outstanding refresh token that expires ``expires_in`` from now (a negative one already has), the jti.

        ``orphan``: its member was deleted (the token row keeps no user)."""
        token = OutstandingToken.objects.create(
            user=None if orphan else self.member,
            jti=uuid4().hex,
            token="header.payload.signature",
            created_at=self.now - 8 * DAY,
            expires_at=self.now + expires_in,
        )
        if blacklisted:
            BlacklistedToken.objects.create(token=token)
        return token.jti

    def snapshot(self):
        """The jtis of the outstanding tokens and of the blacklisted ones."""
        return (
            set(OutstandingToken.objects.values_list("jti", flat=True)),
            set(BlacklistedToken.objects.values_list("token__jti", flat=True)),
        )

    def test_expired_tokens_go_with_their_blacklist_entries_and_live_tokens_stay(self):
        gone = {
            self.issue(-DAY),
            self.issue(-2 * DAY, blacklisted=True),  # what a rotated token is left as
            self.issue(-DAY, orphan=True),
        }
        live = self.issue(DAY)
        logged_out = self.issue(2 * DAY, blacklisted=True)  # blacklisted, still inside its lifetime
        orphaned = self.issue(DAY, orphan=True)

        self.assertEqual(flush_expired_tokens(), len(gone))

        self.assertEqual(self.snapshot(), ({live, logged_out, orphaned}, {logged_out}))

    def test_a_token_is_flushed_from_the_moment_it_expires_and_not_before(self):
        due = OutstandingToken.objects.create(user=self.member, jti="due", token="t", expires_at=self.now)
        OutstandingToken.objects.create(
            user=self.member, jti="later", token="t", expires_at=self.now + timedelta(microseconds=1)
        )

        self.assertEqual(flush_expired_tokens(now=due.expires_at), 1)

        self.assertEqual(self.snapshot()[0], {"later"})

    def test_a_blacklisted_token_that_has_not_expired_is_still_refused_after_the_flush(self):
        refresh = RefreshToken.for_user(self.member)
        refresh.blacklist()
        self.issue(-DAY)  # something for the flush to delete

        self.assertEqual(flush_expired_tokens(), 1)

        with self.assertRaisesMessage(TokenError, "blacklisted"):
            RefreshToken(str(refresh))

    def test_the_flush_runs_in_batches_and_a_stop_request_ends_it_after_the_batch_in_flight(self):
        for _index in range(5):
            self.issue(-DAY, blacklisted=True)
        asked = []

        def stop_after_one_batch():
            asked.append(True)
            return len(asked) > 1

        self.assertEqual(flush_expired_tokens(batch_size=2, should_stop=stop_after_one_batch), 2)
        self.assertEqual(OutstandingToken.objects.count(), 3)
        self.assertEqual(flush_expired_tokens(batch_size=2, should_stop=lambda: True), 0)  # asked before any batch
        self.assertEqual(OutstandingToken.objects.count(), 3)

        self.assertEqual(flush_expired_tokens(batch_size=2), 3)  # the next run carries on

        self.assertEqual(self.snapshot(), (set(), set()))

    def test_nothing_expired_flushes_nothing_and_a_backlog_of_whole_batches_ends_cleanly(self):
        live = self.issue(DAY)
        self.assertEqual(flush_expired_tokens(), 0)
        for _index in range(4):
            self.issue(-DAY)

        self.assertEqual(flush_expired_tokens(batch_size=2), 4)  # two full batches, then an empty look

        self.assertEqual(self.snapshot(), ({live}, set()))

    def test_a_batch_that_deletes_nothing_ends_the_flush_instead_of_spinning(self):
        # The rows were listed but are gone by the time they are deleted (another flush got there first).
        for _index in range(3):
            self.issue(-DAY)
        asked = []

        def stop_after_five_looks():
            asked.append(True)
            return len(asked) > 5

        with patch.object(QuerySet, "delete", return_value=(0, {})):
            self.assertEqual(flush_expired_tokens(batch_size=2, should_stop=stop_after_five_looks), 0)

        self.assertEqual(len(asked), 1)

    def test_a_batch_size_below_one_is_refused(self):
        with self.assertRaisesMessage(ValueError, "at least 1"):
            flush_expired_tokens(batch_size=0)

    def test_it_deletes_what_simplejwts_flushexpiredtokens_command_deletes(self):
        for expires_in, blacklisted, orphan in (
            (-DAY, False, False),
            (-DAY, True, False),
            (DAY, False, False),
            (DAY, True, False),
            (-2 * DAY, False, True),
            (2 * DAY, False, True),
        ):
            self.issue(expires_in, blacklisted=blacklisted, orphan=orphan)
        before = self.snapshot()

        with transaction.atomic():
            call_command("flushexpiredtokens", stdout=StringIO())
            left_by_the_command = self.snapshot()
            transaction.set_rollback(True)  # back to the rows above, for the flush under test
        self.assertEqual(self.snapshot(), before)
        flushed = flush_expired_tokens()

        self.assertEqual(self.snapshot(), left_by_the_command)
        self.assertEqual(flushed, len(before[0]) - len(left_by_the_command[0]))
        self.assertGreater(flushed, 0)
