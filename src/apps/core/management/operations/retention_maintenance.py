"""The background worker's retention tasks for two sets of rows no other task covers: the expired JWT refresh tokens
and the finished jobs of the kinds that have no purge of their own. ``worker_maintenance`` lists them in
``MAINTENANCE_TASKS``, in their order among the other tasks."""

import logging

from apps.authn.services.account.session_revocation import flush_expired_tokens
from apps.core.services.background_jobs import purge_finished_jobs_of_kinds

# The worker command's logger: maintenance logs under the same name as the rest of the worker.
logger = logging.getLogger("apps.core.management.commands.run_background_worker")

# The job kinds whose finished jobs the "Finished background job purge" deletes a week after they finished
# (``background_jobs.FINISHED_JOB_RETENTION``). Every registered kind is in exactly one of three places, and a test
# pins it: here; in a purge of its own (the bounce scan, delivery trace, helpdesk ingest and intake, inbox poll and
# dynamic forms export jobs, run by the tasks that own them); or kept on purpose (``cms.amplify_redirects``: its
# finished jobs are the configuration ledger that ``_latest_known_amplify_configuration`` reads, "durable and
# retained"). A new kind goes into one of them when it is registered.
PURGED_JOB_KINDS = (
    "authn.member_sheet_sync",
    "authn.notification_email",
    "event.registration_sheet_sync",
    "event.ticket_email",
    "helpdesk.notify_staff",
    "helpdesk.send_reply",
    "mail.email_recipient",
    "mail.sms_recipient",
    "mail.ticket_sms",
)


def flush_token_tables(should_stop=None) -> None:
    # SimpleJWT's outstanding refresh tokens that have expired, and their blacklist entries (the work of its
    # ``flushexpiredtokens`` command, in batches). A blacklisted token that has not expired stays: the entry refuses it.
    if flushed := flush_expired_tokens(should_stop=should_stop):
        logger.info("Flushed %d expired JWT refresh tokens", flushed)


def purge_finished_background_jobs(should_stop=None) -> None:
    # Succeeded, failed and cancelled jobs a week after they finished. Uncertain jobs (they wait for an Admin) and every
    # waiting or running job stay, however old.
    result = purge_finished_jobs_of_kinds(PURGED_JOB_KINDS, should_stop=should_stop)
    purged = {kind: count for kind, count in result.items() if count}
    if purged:
        logger.info(
            "Purged %d finished background jobs (%s)",
            sum(purged.values()),
            ", ".join(f"{kind}: {count}" for kind, count in purged.items()),
        )
