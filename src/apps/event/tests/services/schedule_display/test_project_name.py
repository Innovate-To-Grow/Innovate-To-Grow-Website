"""``{{winner N name}}``: the project's part of a grand winner. Mirrors projectName in winnersPlaceholders.ts, whose
test (winnersPlaceholders.test.ts) checks the same cases."""

import time

from django.test import SimpleTestCase

from apps.event.services.schedule_display import project_name


class ProjectNameTest(SimpleTestCase):
    def test_the_name_is_what_follows_the_team_number(self):
        cases = [
            ("CAP-202: Once Upon a Spine", "Once Upon a Spine"),
            ("  CSE-417 :  CADalysts  ", "CADalysts"),
            ("CAP-202: Part one: the sequel", "Part one: the sequel"),
            ("Team Rocket: Launch", "Team Rocket: Launch"),
            ("Alpha: Launch", "Alpha: Launch"),
            ("CAP-202:   ", "CAP-202:   "),
            ("CAP-202 Once Upon a Spine", "CAP-202 Once Upon a Spine"),
            ("", ""),
        ]
        for winner, name in cases:
            with self.subTest(winner=winner):
                self.assertEqual(project_name(winner), name)

    def test_a_long_winner_without_a_team_number_stays_quick(self):
        long = " " * 50_000 + "a1" * 50_000 + " b"
        started = time.perf_counter()

        self.assertEqual(project_name(long), long)
        self.assertLess(time.perf_counter() - started, 1)
