"""Outcomes of building an export that its callers (the background job, the in-process fallback) translate.

Messages are fixed, safe strings: they reach the export row, the admin and the job's ``last_error``, so they never
carry answers, file names, storage keys or exception text.
"""


class RetryableExportError(Exception):
    """A temporary failure (storage or database unavailable): the background job retries the whole export."""


class SelectionChanged(RetryableExportError):
    """An edit introduced a version that the column plan did not include."""


class ExportFailed(Exception):
    """The export was marked failed with a safe message; nothing to retry."""


class ExportCancelled(Exception):
    """The export row was deleted or changed state while it was being built; the work is abandoned."""


PERMISSION_REVOKED = "Permission was revoked."
BUILD_FAILED = "The export could not be created."
TEMPORARY_FAILURE = "A temporary error interrupted the export. Retry it later."
RETRYING = "A temporary error interrupted the export; it will be retried automatically."
RETRIES_EXHAUSTED = "The export failed after several attempts. Retry it later."
CANCELLED = "The export was cancelled."
NOT_STARTED = "The export could not be started. Retry it."
STALLED = "The export did not finish. Retry it."
