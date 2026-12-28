"""Coordinate independent database connections in the page concurrency tests."""

import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from django.db import connection, connections


@contextmanager
def pending_call():
    """Allow independent requests to commit on different PostgreSQL connections."""

    def run(fn):
        try:
            return fn()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        yield lambda fn: pool.submit(run, fn)


def wait_for_db_lock(future):
    """Verify that the expected request actually waits for this transaction."""
    until = time.monotonic() + 8
    with connection.cursor() as cursor:
        while time.monotonic() < until:
            cursor.execute("SELECT pg_stat_clear_snapshot()")
            cursor.execute(
                "SELECT 1 FROM pg_stat_activity "
                "WHERE datname = current_database() AND pg_backend_pid() = ANY(pg_blocking_pids(pid))"
            )
            if cursor.fetchone() is not None:
                return
            if future.done():
                raise AssertionError(f"Request finished before the expected wait: {str(future.result())[:160]}")
            time.sleep(0.02)
    raise AssertionError("Timed out waiting for PostgreSQL to confirm the blocked request")
