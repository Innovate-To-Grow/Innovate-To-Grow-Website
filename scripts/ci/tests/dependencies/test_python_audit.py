"""Regression checks for the Pillow finding that blocked CI starting with run 3373."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from unittest.mock import patch

from scripts.ci.dependencies import audit_python

REVIEWED = date(2026, 12, 22)


def report():
    return {
        "dependencies": [
            {"name": "django", "version": "5.2.20", "vulns": []},
            {
                "name": "pillow",
                "version": "13.0.0",
                "vulns": [{"id": "GHSA-rr9w-vmjp-9cg9", "fix_versions": []}],
            },
        ],
        "fixes": [],
    }


class PythonAuditTests(unittest.TestCase):
    def setUp(self):
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))

    def test_only_the_reviewed_unpatched_finding_warns(self):
        self.assertEqual(audit_python.check_report(report(), 1, REVIEWED), 0)
        self.assertIn("::warning", self.output.getvalue())
        self.assertIn("GHSA-rr9w-vmjp-9cg9", self.output.getvalue())

    def test_clean_audit_stays_green_after_expiration(self):
        clean = report()
        clean["dependencies"][1].update(version="13.1.0", vulns=[])
        self.assertEqual(audit_python.check_report(clean, 0, date(2027, 1, 16)), 0)
        self.assertNotIn("::warning", self.output.getvalue())

    def test_any_other_package_version_advisory_or_available_fix_blocks(self):
        for change in [
            {"name": "another-package"},
            {"version": "12.0.0"},
            {"vulns": [{"id": "GHSA-aaaa-bbbb-cccc", "fix_versions": []}]},
            {"vulns": [{"id": "GHSA-rr9w-vmjp-9cg9", "fix_versions": ["13.1.0"]}]},
        ]:
            with self.subTest(change=change):
                data = report()
                data["dependencies"][1].update(change)
                self.assertEqual(audit_python.check_report(data, 1, REVIEWED), 1)

    def test_additional_finding_is_reported_and_blocks(self):
        data = report()
        data["dependencies"][0]["vulns"].append({"id": "PYSEC-2026-123", "fix_versions": ["5.2.21"]})
        self.assertEqual(audit_python.check_report(data, 1, REVIEWED), 1)
        self.assertIn("PYSEC-2026-123", self.output.getvalue())
        self.assertIn("5.2.21", self.output.getvalue())

    def test_expired_exception_and_image_math_usage_block(self):
        self.assertEqual(audit_python.check_report(report(), 1, date(2027, 1, 16)), 1)
        for source in [b"from PIL import ImageMath", b"import PIL._imagingmath"]:
            with self.subTest(source=source), patch("pathlib.Path.read_bytes", return_value=source):
                self.assertEqual(audit_python.check_report(report(), 1, REVIEWED), 1)

    @patch("scripts.ci.dependencies.audit_python.subprocess.run")
    def test_cli_uses_the_full_requirements_and_evaluates_the_report(self, run):
        run.return_value.returncode = 1
        run.return_value.stdout = json.dumps(report())
        with patch("scripts.ci.dependencies.audit_python.date") as clock:
            clock.today.return_value = REVIEWED
            self.assertEqual(audit_python.main(), 0)
        args = run.call_args.args[0]
        self.assertEqual(args[args.index("-r") + 1], "requirements.txt")
        self.assertIn("--strict", args)
        self.assertNotIn("--ignore-vuln", args)
        self.assertEqual(run.call_args.kwargs["cwd"], audit_python.SRC)

    @patch("scripts.ci.dependencies.audit_python.subprocess.run")
    def test_scanner_errors_skipped_packages_and_bad_reports_fail_closed(self, run):
        skipped = report()
        skipped["dependencies"].append({"name": "unavailable", "skip_reason": "unknown"})
        for status, output in [
            (1, b""),
            (0, b"{}"),
            (0, b'{"dependencies": []}'),
            (1, json.dumps(skipped)),
            (0, json.dumps(report())),
            (2, json.dumps(report())),
        ]:
            with self.subTest(status=status, output=output):
                run.return_value.returncode = status
                run.return_value.stdout = output
                self.assertEqual(audit_python.main(), 1)
