"""plan_past_projects_sync: the sync's own matching as a dry run, and the config lock the sync now takes."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase

from apps.projects.models import PastProjectsSheetConfig, Project, Semester
from apps.projects.services.sheet_sync import plan_past_projects_sync, sync_past_projects


def row(team, title, term="2024-2 Fall", cls="CSE", **extra):
    return {"Year-Semester": term, "Class": cls, "Team#": team, "Project Title": title, **extra}


class PastProjectsPlanTests(TestCase):
    def setUp(self):
        cache.clear()
        self.config = PastProjectsSheetConfig.objects.create(name="Prod", is_active=True)
        self.fall = Semester.objects.create(year=2024, season=2, is_published=True)
        self.hidden = Semester.objects.create(year=2023, season=1, is_published=False)
        sheet = {"semester": self.fall, "source": Project.Source.SHEET, "class_code": "CSE"}
        self.same = Project.objects.create(team_number="1", project_title="Same", **sheet)
        self.renamed = Project.objects.create(team_number="2", project_title="Old", **sheet)
        self.stale = Project.objects.create(team_number="3", project_title="Stale", **sheet)
        self.duplicate = Project.objects.create(team_number="1", project_title="Same", **sheet)
        Project.objects.create(semester=self.fall, team_number="4", project_title="Manual")
        self.records = [
            row("1", "Same"),
            row("2", "New", Organization="Org"),
            row("5", "Fresh", term="2027-1 Spring"),
            row("6", "Also fresh", term="2027-2 Fall"),
            row("7", "Back", term="2023-1 Spring"),
            row("7", "Repeat", term="2023-1 Spring"),
            row("8", "", term="2024-2 Fall"),
        ]

    def test_the_plan_matches_what_the_sync_then_does_and_writes_nothing(self):
        semesters = list(Semester.objects.values_list("pk", "is_published"))
        plan = plan_past_projects_sync(self.records)
        self.assertEqual(list(Semester.objects.values_list("pk", "is_published")), semesters)
        self.assertEqual(Project.objects.get(pk=self.renamed.pk).project_title, "Old")
        self.assertEqual(plan.rows_read, 7)
        self.assertEqual(plan.rows_skipped, 2)
        self.assertEqual(plan.importable, 5)
        self.assertEqual(plan.existing, 4)
        self.assertEqual(plan.duplicate_existing, 1)
        self.assertEqual(plan.unchanged, 1)
        self.assertEqual(
            [(p.pk, fields) for p, fields in plan.to_update], [(self.renamed.pk, ["project_title", "organization"])]
        )
        self.assertEqual(plan.to_update[0][0].project_title, "Old")  # the stored values, not the sheet's
        self.assertEqual({p.pk for p in plan.to_delete}, {self.stale.pk, max(self.same.pk, self.duplicate.pk)})
        self.assertEqual(sorted((s.year, s.season) for s in plan.semesters_created), [(2027, 1), (2027, 2)])
        self.assertEqual([s.pk for s in plan.semesters_published], [self.hidden.pk])

        stats = sync_past_projects(self.config, records=self.records)
        self.assertEqual(stats.projects_created, len(plan.to_create))
        self.assertEqual(stats.projects_updated, len(plan.to_update))
        self.assertEqual(stats.projects_deleted, len(plan.to_delete))

    def test_the_sync_locks_its_config_row_first(self):
        with patch.object(
            PastProjectsSheetConfig.objects,
            "select_for_update",
            wraps=PastProjectsSheetConfig.objects.select_for_update,
        ) as lock:
            sync_past_projects(self.config, records=self.records)
        lock.assert_called_once_with()
