"""The worker recovers when PostgreSQL drops its connection (a failover, a reboot, a maintenance upgrade).

Django closes broken connections around every web request; the worker loop has no requests, so before it did this
itself every later cycle failed on the dead connection ("connection already closed") and no job ran again until the
task was restarted.
"""

from io import StringIO
from unittest import skipUnless
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.db import DEFAULT_DB_ALIAS, OperationalError, connection, connections
from django.test import SimpleTestCase, TransactionTestCase

from apps.core.management.commands import run_background_worker
from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import enqueue_job

LOGGER_NAME = "apps.core.management.commands.run_background_worker"
CYCLE_FAILED = "Background worker maintenance/claim cycle failed"


def run_cycle(handler=None, **patches):
    """One worker cycle (``--once``) with maintenance, startup scheduling and metrics publishing stubbed out."""
    stubs = ("schedule_startup_reconciliation", "run_maintenance", "publish_worker_metrics")
    with (
        patch.object(run_background_worker.signal, "signal"),
        patch("apps.core.services.background_jobs.worker.get_handler", return_value=handler or (lambda _job: None)),
        patch.multiple(run_background_worker, **{name: MagicMock() for name in stubs}, **patches),
    ):
        run_background_worker.Command(stdout=StringIO()).handle(
            once=True, batch_size=5, poll_seconds=0.25, stale_minutes=10, key_purge_seconds=3600
        )


@skipUnless(connection.vendor == "postgresql", "dropping a server connection needs PostgreSQL")
class WorkerReconnectsAfterTheServerDropsItsConnectionTests(TransactionTestCase):
    """A real server-side drop (``pg_terminate_backend``), outside any transaction, as in the deployed worker."""

    def setUp(self):
        cache.clear()
        self.ran = []
        run_cycle(self.ran.append)  # a healthy cycle first: the worker holds its connection
        self.job, _created = enqueue_job(kind="test.reconnect", dedupe_key="after-drop", payload={})

    def drop_the_worker_connection(self, *, persistent, health_checks=False):
        """Terminate the server process behind the worker's connection, from a second connection."""
        connection.ensure_connection()
        if persistent:  # as with DB_CONN_MAX_AGE > 0 (the default 0 expires the connection after each cycle)
            connection.close_at = None
            connection.health_check_enabled = health_checks
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            pid = cursor.fetchone()[0]
        killer = connections.create_connection(DEFAULT_DB_ALIAS)
        try:
            with killer.cursor() as cursor:
                cursor.execute("SELECT pg_terminate_backend(%s)", [pid])
                self.assertTrue(cursor.fetchone()[0])
        finally:
            killer.close()

    def assert_the_job_ran(self):
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, BackgroundJob.Status.SUCCEEDED)
        self.assertEqual([job.pk for job in self.ran], [self.job.pk])

    def test_the_next_cycle_reconnects_when_connections_expire(self):
        self.drop_the_worker_connection(persistent=False)

        with self.assertNoLogs(LOGGER_NAME, level="ERROR"):
            run_cycle(self.ran.append)

        self.assert_the_job_ran()

    def test_a_health_checked_persistent_connection_is_replaced_before_the_cycle_uses_it(self):
        self.drop_the_worker_connection(persistent=True, health_checks=True)

        with self.assertNoLogs(LOGGER_NAME, level="ERROR"):
            run_cycle(self.ran.append)

        self.assert_the_job_ran()

    def test_a_query_failing_on_the_dropped_connection_is_followed_by_a_reconnect(self):
        self.drop_the_worker_connection(persistent=True, health_checks=False)

        with self.assertLogs(LOGGER_NAME, level="ERROR") as logs:
            run_cycle(self.ran.append)
        # Only the query that met the dead connection failed; metrics already ran on a new one.
        self.assertEqual([record.getMessage() for record in logs.records], [CYCLE_FAILED])
        self.assertIsInstance(logs.records[0].exc_info[1], OperationalError)
        with self.assertNoLogs(LOGGER_NAME, level="ERROR"):
            run_cycle(self.ran.append)

        self.assert_the_job_ran()


class ReleaseBrokenConnectionsTests(SimpleTestCase):
    """Where the worker releases connections; runs on every database backend."""

    def fake_connections(self, *, in_atomic_block=False):
        fake = MagicMock(in_atomic_block=in_atomic_block)
        return fake, patch.object(run_background_worker.connections, "all", return_value=[fake])

    def test_every_cycle_starts_by_releasing_broken_or_expired_connections(self):
        fake, patched = self.fake_connections()
        with patched:
            run_cycle(recover_stale_jobs=MagicMock(), claim_jobs=MagicMock(return_value=[]), worker_metrics=dict)

        fake.close_if_unusable_or_obsolete.assert_called_once_with()

    def test_a_failed_step_releases_the_connection_before_the_next_step(self):
        fake, patched = self.fake_connections()
        recover = MagicMock(side_effect=RuntimeError("server closed the connection unexpectedly"))
        with patched, self.assertLogs(LOGGER_NAME, level="ERROR"):
            run_cycle(recover_stale_jobs=recover, claim_jobs=MagicMock(), worker_metrics=dict)

        # At the start of the cycle and again after the failed recovery query.
        self.assertEqual(fake.close_if_unusable_or_obsolete.call_count, 2)

    def test_a_failed_maintenance_task_releases_the_connection_for_the_next_task(self):
        fake, patched = self.fake_connections()
        ran = []
        tasks = [("first", MagicMock(side_effect=RuntimeError("dropped"))), ("second", ran.append)]
        with patched, self.assertLogs(LOGGER_NAME, level="ERROR"):
            run_background_worker.run_maintenance(tasks)

        fake.close_if_unusable_or_obsolete.assert_called_once_with()
        self.assertEqual(ran, [None])

    def test_a_connection_inside_a_transaction_is_left_to_its_owner(self):
        fake, patched = self.fake_connections(in_atomic_block=True)
        with patched:
            run_background_worker.release_broken_connections()

        fake.close_if_unusable_or_obsolete.assert_not_called()
