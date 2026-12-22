"""The background worker's periodic maintenance tasks, in their order (``MAINTENANCE_TASKS``).
``commands/run_background_worker.py`` runs them with ``run_maintenance`` every ``--maintenance-seconds``. The email
tasks live in ``email_maintenance``."""

import logging

from apps.authn.services.members.import_.review.staging.purge import purge_member_imports
from apps.authn.services.security.hybrid.kem_manager import purge_retired_auth_kem_keypairs
from apps.authn.services.security.login_guard import purge_expired_failure_windows
from apps.authn.services.security.rsa.rsa_manager import purge_retired_auth_keypairs
from apps.authn.services.send_verification import cleanup_expired_records, clear_expired_sessions
from apps.core.services.delivery_rates import run_maintenance as run_delivery_rate_maintenance
from apps.dynamic_forms.services.exports.upkeep import run_cleanup as run_dynamic_form_cleanup
from apps.helpdesk.services.ingest.pipeline.jobs import ensure_scheduled as ensure_helpdesk_ingest_scheduled
from apps.helpdesk.services.ingest.pipeline.jobs import purge_finished_jobs as purge_finished_helpdesk_ingests
from apps.helpdesk.services.intake.jobs import ensure_scheduled as ensure_helpdesk_intake_scheduled
from apps.helpdesk.services.intake.jobs import purge_finished_jobs as purge_finished_helpdesk_intake_scans
from apps.helpdesk.services.sla.automation import run as run_helpdesk_automation
from apps.helpdesk.services.tickets.retention import purge_expired as purge_expired_helpdesk
from apps.mail.services.inbox.polling.poller import ensure_scheduled as ensure_inbox_poll_scheduled
from apps.mail.services.inbox.polling.poller import purge_finished_jobs as purge_finished_inbox_polls
from apps.mail.services.sms.policy.opt_out_sync import run_scheduled as sync_sms_opt_outs
from apps.mcp_server.services.maintenance import purge_expired_mcp_records
from apps.system_intelligence.services.public_assistant import purge_expired_public_assistant_budgets

from . import email_maintenance

# The worker command's logger: maintenance logs under the same name as the rest of the worker.
logger = logging.getLogger("apps.core.management.commands.run_background_worker")


def _purge_retired_keys(should_stop=None) -> None:
    if purge_retired_auth_keypairs():
        # Keep key material and values derived from the key store out of logs. The static event is enough for
        # operators; detailed counts belong in controlled metrics.
        logger.info("Purged retired RSA keypair rows")


def _purge_retired_hybrid_keys(should_stop=None) -> None:
    # A task of its own, so an RSA purge failure never leaves retired hybrid keys behind (and vice versa).
    if purge_retired_auth_kem_keypairs():
        logger.info("Purged retired hybrid keypair rows")


def _purge_public_assistant_budgets(should_stop=None) -> None:
    if purge_expired_public_assistant_budgets():
        # Do not log counts or IP-derived identifiers. Operators only need confirmation that maintenance is active.
        logger.info("Purged expired public assistant budget rows")


def _cleanup_send_verification(should_stop=None) -> None:
    result = cleanup_expired_records(should_stop=should_stop)
    if any(result.values()):
        logger.info(
            "Send verification cleanup: expired %(expired_challenges)d challenges; deleted %(deleted_challenges)d "
            "challenges and %(deleted_requests)d send requests",
            result,
        )


def _clear_expired_sessions(should_stop=None) -> None:
    cleared = clear_expired_sessions(should_stop=should_stop)
    if cleared:
        logger.info("Cleared %d expired sessions", cleared)


def _purge_login_failure_windows(should_stop=None) -> None:
    # Only windows that have already ended are deleted, so this never lifts a password-login lockout early.
    if purged := purge_expired_failure_windows(should_stop=should_stop):
        logger.info("Purged %d expired login failure windows", purged)


def _purge_member_imports(should_stop=None) -> None:
    # Unapplied member imports past their lifetime, and the sheet values / rows of old applied ones (MEMBER_IMPORT).
    result = purge_member_imports(should_stop=should_stop)
    if any(result.values()):
        logger.info(
            "Member import retention: deleted %(expired)d expired and %(deleted)d old imports; blanked %(blanked)d",
            result,
        )


def _delivery_rate_maintenance(should_stop=None) -> None:
    # Re-read the provider limits that are due (SES, AWS SMS) and purge old usage buckets and idle state rows.
    result = run_delivery_rate_maintenance()
    if result.buckets_purged or result.states_purged:
        logger.info(
            "Delivery-rate maintenance: purged %d usage buckets and %d idle states",
            result.buckets_purged,
            result.states_purged,
        )


def _sync_sms_opt_outs(should_stop=None) -> None:
    # Read the sending number's opted-out list from AWS (read only) into Mail → SMS Opt-outs, when it is on in SMS
    # Settings; the sync records its own outcome and log line.
    sync_sms_opt_outs(should_stop=should_stop)


def _schedule_helpdesk_intake(should_stop=None) -> None:
    # The helpdesk's own Inbox scan chains itself; this starts it at start-up and restarts it if the chain broke.
    if ensure_helpdesk_intake_scheduled():
        logger.debug("Queued a helpdesk intake scan")


def _schedule_helpdesk_ingest(should_stop=None) -> None:
    # The ingest is queued by each intake scan that records new mail and chains itself; this restarts it if mail waits.
    if ensure_helpdesk_ingest_scheduled():
        logger.debug("Queued a helpdesk ingest run")


def _schedule_inbox_poll(should_stop=None) -> None:
    # The universal inbox's new-mail poll chains itself; this starts it at start-up and restarts it if the chain broke.
    if ensure_inbox_poll_scheduled():
        logger.debug("Queued an inbox poll")
    if purged := purge_finished_inbox_polls():
        logger.info("Purged %d finished inbox poll jobs", purged)


def _purge_helpdesk(should_stop=None) -> None:
    # Ticket bodies, attachments and tickets past the retention periods set in Helpdesk → Settings.
    result = {
        **purge_expired_helpdesk(should_stop=should_stop),
        "ingest_jobs": purge_finished_helpdesk_ingests(),
        "intake_scans": purge_finished_helpdesk_intake_scans(),
    }
    if any(result.values()):
        logger.info(
            "Helpdesk retention: purged %(automated_bodies)d automated, %(spam_bodies)d spam and %(closed_bodies)d "
            "closed-ticket bodies and %(attachments)d attachments; deleted %(tickets)d tickets, %(ingest_jobs)d "
            "finished ingest jobs and %(intake_scans)d finished intake scans",
            result,
        )


def _helpdesk_automation(should_stop=None) -> None:
    # Resolved tickets past Helpdesk → Settings' auto-close period close; SLA clocks past their due time are flagged.
    result = run_helpdesk_automation(should_stop=should_stop)
    if any(result.values()):
        logger.info(
            "Helpdesk automation: auto-closed %(auto_closed)d resolved tickets; flagged %(sla_breaches)d SLA breaches",
            result,
        )


def _dynamic_forms_cleanup(should_stop=None) -> None:
    # Dynamic forms retention: abandoned and removed uploads, expired exports, stale drafts, two-year-old audit events.
    result = run_dynamic_form_cleanup(should_stop=should_stop)
    if any(result.values()):
        logger.info(
            "Dynamic forms cleanup: deleted %(temporary_uploads)d temporary and %(rejected_uploads)d rejected uploads; "
            "failed %(stalled_exports)d stalled and expired %(expired_exports)d exports; deleted %(export_rows)d "
            "export rows, %(export_jobs)d export jobs, %(response_drafts)d drafts and %(audit_events)d audit events",
            result,
        )


def _purge_mcp_records(should_stop=None) -> None:
    # Expired MCP authorization requests, codes and tokens, and the call log, changes and approvals past retention.
    result = purge_expired_mcp_records(should_stop=should_stop)
    if any(result.values()):
        logger.info(
            "MCP cleanup: deleted %(requests)d authorization requests, %(codes)d codes, %(access_tokens)d access "
            "tokens and %(refresh_tokens)d refresh tokens; past retention %(calls)d calls, %(changes)d changes and "
            "%(approvals)d approvals",
            result,
        )


# Periodic maintenance, run in this order every ``--maintenance-seconds`` (hourly by default). Each entry is
# ``(name, callable)``; ``run_maintenance`` isolates every call, so one failure never stops the worker or the rest.
# Every callable takes the stop check: the batched tasks (the three cleanups, the member import purge, the
# bounced-address counting, the email telemetry retention, the helpdesk retention, the MCP cleanup and the dynamic
# forms cleanup) hand it to their batch loops, so a stop request ends them after the batch in flight; the two
# single-statement purges, the delivery-rate upkeep, the certificate expiry check, the scan, trace and ingest
# scheduling and the SMS opt-out sync ignore it; the helpdesk automation checks it between tickets.
MAINTENANCE_TASKS = (
    ("Retired RSA key purge", _purge_retired_keys),
    ("Retired hybrid key purge", _purge_retired_hybrid_keys),
    ("Public assistant budget purge", _purge_public_assistant_budgets),
    ("Send verification cleanup", _cleanup_send_verification),
    ("Expired session cleanup", _clear_expired_sessions),
    ("Login failure window purge", _purge_login_failure_windows),
    ("Member import purge", _purge_member_imports),
    ("Delivery-rate maintenance", _delivery_rate_maintenance),
    ("Microsoft Graph certificate expiry check", email_maintenance.check_graph_certificate_expiry),
    ("Email bounce scan scheduling", email_maintenance.schedule_bounce_scans),
    ("Email delivery trace scheduling", email_maintenance.schedule_delivery_traces),
    ("Bounced address counting", email_maintenance.count_bounced),
    ("SMS opt-out sync", _sync_sms_opt_outs),
    ("Email telemetry retention", email_maintenance.purge_email_telemetry),
    ("Helpdesk intake scheduling", _schedule_helpdesk_intake),
    ("Helpdesk ingest scheduling", _schedule_helpdesk_ingest),
    ("Helpdesk SLA and auto-close", _helpdesk_automation),
    ("Helpdesk retention", _purge_helpdesk),
    ("Inbox poll scheduling", _schedule_inbox_poll),
    ("MCP cleanup", _purge_mcp_records),
    ("Dynamic forms cleanup", _dynamic_forms_cleanup),
)
