"""Builders for the sponsor wall tests."""

import datetime
import shutil
import tempfile

from django.test import override_settings

from apps.event.models import CurrentProject, CurrentProjectSchedule
from apps.projects.models import Project, Semester


def past_project(organization, *, year=2024, season=Semester.Season.FALL, published=True, team="1"):
    semester, _ = Semester.objects.get_or_create(year=year, season=season, defaults={"is_published": published})
    return Project.objects.create(
        semester=semester,
        class_code="CAP",
        team_number=team,
        project_title=f"Project {team}",
        organization=organization,
    )


def current_project(organization, *, active=True, date=datetime.date(2026, 12, 4), team="1"):
    schedule = CurrentProjectSchedule.objects.filter(is_active=active, date=date).first()
    if schedule is None:
        schedule = CurrentProjectSchedule.objects.create(name="Demo Day", date=date, is_active=active)
    return CurrentProject.objects.create(
        schedule=schedule,
        class_code="CAP",
        team_number=team,
        project_title=f"Current {team}",
        organization=organization,
    )


class TempMediaMixin:
    """Keep the logo files a test uploads out of the developer's media folder."""

    def setUp(self):
        super().setUp()
        media_root = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=media_root)
        override.enable()
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        self.addCleanup(override.disable)
