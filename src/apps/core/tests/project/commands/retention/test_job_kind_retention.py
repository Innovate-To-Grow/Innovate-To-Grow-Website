"""Every registered background job kind has a retention decision: purged here, purged by its own task, or kept."""

from django.test import SimpleTestCase

from apps.core.management.operations.retention_maintenance import PURGED_JOB_KINDS
from apps.core.services.background_jobs import registered_job_kinds

# The kinds with a purge of their own, run by the task that owns them (each module's ``purge_finished_jobs``):
# the bounce scan and delivery trace (``email_maintenance``), the helpdesk ingest and intake scans and the inbox poll
# (``worker_maintenance``), and the dynamic forms export (its cleanup).
PURGED_BY_THEIR_OWN_TASK = {
    "core.email_bounce_scan",
    "core.email_delivery_trace",
    "dynamic_forms.export_responses",
    "helpdesk.ingest_inbound",
    "helpdesk.intake_scan",
    "mail.inbox_poll",
}
# Kept on purpose: the Amplify redirect sync's finished jobs are the configuration ledger the next sync reads
# (``cms.services.amplify.config``: "durable and retained, so their snapshots also form the shared generation ledger").
KEPT = {"cms.amplify_redirects"}


class JobKindRetentionTests(SimpleTestCase):
    def test_every_registered_kind_is_purged_by_the_retention_task_by_its_own_task_or_kept_on_purpose(self):
        decided = set(PURGED_JOB_KINDS) | PURGED_BY_THEIR_OWN_TASK | KEPT
        registered = set(registered_job_kinds())

        self.assertEqual(
            registered - decided,
            set(),
            "A registered job kind has no retention decision, so its finished jobs pile up. Add it to "
            "PURGED_JOB_KINDS (apps/core/management/operations/retention_maintenance.py) once you have checked that "
            "nothing reads its finished jobs and that its dedupe key may be reused a week later; give it a purge of "
            "its own like the bounce scan's; or list it in KEPT here with the reason.",
        )
        self.assertEqual(
            decided - registered,
            set(),
            "Retention names a job kind that is not registered: it was renamed or removed.",
        )

    def test_a_kind_has_one_retention_decision(self):
        decisions = [set(PURGED_JOB_KINDS), PURGED_BY_THEIR_OWN_TASK, KEPT]

        self.assertEqual(len(PURGED_JOB_KINDS), len(set(PURGED_JOB_KINDS)))
        for index, decision in enumerate(decisions):
            for other in decisions[index + 1 :]:
                self.assertEqual(decision & other, set())
