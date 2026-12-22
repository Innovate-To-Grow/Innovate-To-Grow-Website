"""Every audit action the form audit trail offers is recorded somewhere: no choice suggests coverage that does not exist.

Profile updates made from a form are audited by authn (the member's admin history ``LogEntry`` and an id-only log
line), not by the form audit trail, so there is no ``profile_updated`` action."""

from pathlib import Path

from django.test import SimpleTestCase

from apps.dynamic_forms.constants import AuditAction

APP_ROOT = Path(__file__).resolve().parents[3]


def _source_text() -> str:
    parts = []
    for path in APP_ROOT.rglob("*.py"):
        relative = path.relative_to(APP_ROOT).parts
        if relative[0] in {"tests", "migrations"}:
            continue
        parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


class AuditActionCoverageTests(SimpleTestCase):
    def test_every_action_is_recorded_by_application_code(self):
        source = _source_text()
        unused = [action.name for action in AuditAction if f"AuditAction.{action.name}" not in source]
        self.assertEqual(unused, [])

    def test_profile_updates_are_not_a_form_audit_action(self):
        self.assertNotIn("profile_updated", AuditAction.values)
