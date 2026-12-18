"""The ``dynamic_forms.export_responses`` job kind: its name, attempts, claim priority and registered handlers.

Kept apart from the handler so registering the kind (``DynamicFormsConfig.ready()``) imports nothing heavy.
"""

EXPORT_JOB_KIND = "dynamic_forms.export_responses"
EXPORT_MAX_ATTEMPTS = 3
# Claimed after login codes, tickets and notifications (lower runs first; the default is 50).
EXPORT_JOB_PRIORITY = 90
HANDLER_PATH = "apps.dynamic_forms.services.exports.jobs.handler.run_export_job"
STATE_HANDLER_PATH = "apps.dynamic_forms.services.exports.jobs.handler.mirror_export_job_state"


def register_export_jobs() -> None:
    """Register the export job kind (called from ``DynamicFormsConfig.ready()``)."""
    from apps.core.services.background_jobs import register_job_kind

    register_job_kind(
        EXPORT_JOB_KIND, handler=HANDLER_PATH, state_handler=STATE_HANDLER_PATH, priority=EXPORT_JOB_PRIORITY
    )
