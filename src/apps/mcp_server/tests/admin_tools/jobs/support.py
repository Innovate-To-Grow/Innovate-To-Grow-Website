from datetime import date

from apps.authn.models import MemberSheetSyncConfig
from apps.authn.services.members.sheet_sync.scheduler import MEMBER_SHEET_JOB_KIND
from apps.core.models import BackgroundJob
from apps.event.models import Event
from apps.mcp_server.tests.admin_tools.sheets.support import SHEET_ID, SheetCase

Status = BackgroundJob.Status


class JobCase(SheetCase):
    def setUp(self):
        super().setUp()
        self.config = MemberSheetSyncConfig.objects.create(is_enabled=True, google_sheet_id=SHEET_ID)
        BackgroundJob.objects.all().delete()

    def job(self, status=Status.FAILED, kind=MEMBER_SHEET_JOB_KIND, payload=None, **extra):
        values = {"kind": kind, "dedupe_key": f"k{BackgroundJob.objects.count()}", "payload": payload or {}}
        return BackgroundJob.objects.create(status=status, attempts=1, **values, **extra)

    def event(self, **extra):
        event = Event.objects.create(name="Expo", date=date(2026, 5, 1))
        Event.objects.filter(pk=event.pk).update(registration_sheet_id=SHEET_ID, **extra)
        BackgroundJob.objects.all().delete()
        return event

    def status(self, job):
        return self.ok("get_background_job_status", {"job_id": str(job.pk)})
