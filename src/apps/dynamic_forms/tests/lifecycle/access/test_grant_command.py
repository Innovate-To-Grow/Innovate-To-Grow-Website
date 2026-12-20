"""manage.py dynamic_forms_grant: operators grant and revoke per-form capabilities."""

from io import StringIO

from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import TestCase

from apps.authn.models import ContactEmail
from apps.dynamic_forms.access import form_capabilities
from apps.dynamic_forms.constants import CAPABILITIES
from apps.dynamic_forms.models import DynamicFormAuditEvent
from apps.dynamic_forms.tests.helpers import make_admin, make_form, make_member


def run(*args):
    out = StringIO()
    call_command("dynamic_forms_grant", *args, stdout=out)
    return out.getvalue()


class GrantCommandTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin(email="reviewer@example.com")
        ContactEmail.objects.create(member=self.admin, email_address="alias@example.com", email_type="other")
        self.form = make_form(slug="proposal")

    def test_grant_everything_by_default(self):
        output = run("--form", "Proposal", "--member", "Reviewer@Example.com")
        self.assertIn("Capabilities granted.", output)
        self.assertNotIn("reviewer@example.com", output)
        self.assertEqual(form_capabilities(self.admin, self.form), frozenset(CAPABILITIES))
        event = DynamicFormAuditEvent.objects.get(form=self.form)
        self.assertEqual((event.action, event.actor_id), ("grant_added", None))
        self.assertEqual(event.actor_label, "Operator (management command)")

    def test_grant_selected_capabilities_through_any_address(self):
        run("--form", "proposal", "--member", "alias@example.com", "--capabilities", "view_responses, export_responses")
        self.assertEqual(form_capabilities(self.admin, self.form), frozenset({"view_responses", "export_responses"}))

    def test_revoke_some_then_all(self):
        run("--form", "proposal", "--member", "reviewer@example.com")
        output = run("--form", "proposal", "--member", "reviewer@example.com", "--capabilities", "edit", "--revoke")
        self.assertIn("Capabilities removed.", output)
        self.assertNotIn("edit", form_capabilities(self.admin, self.form))
        run("--form", "proposal", "--member", "reviewer@example.com", "--revoke")
        self.assertEqual(form_capabilities(self.admin, self.form), frozenset())
        output = run("--form", "proposal", "--member", "reviewer@example.com", "--revoke")
        self.assertIn("Nothing to remove.", output)
        self.assertIn("nothing", output)

    def test_errors(self):
        make_member(email="plain@example.com")
        cases = [
            (("--form", "missing", "--member", "reviewer@example.com"), "No dynamic form"),
            (("--form", "proposal", "--member", "nobody@example.com"), "No member"),
            (("--form", "proposal", "--member", "plain@example.com"), "Only active Admins"),
            (("--form", "proposal", "--member", "reviewer@example.com", "--capabilities", "edit,fly"), "fly"),
        ]
        for args, message in cases:
            with self.subTest(args=args), self.assertRaises(CommandError) as caught:
                run(*args)
            self.assertIn(message, str(caught.exception))
