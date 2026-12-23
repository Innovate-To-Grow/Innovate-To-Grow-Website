"""B-S2 guard: every admin action of a model the generic tools can change has been reviewed for MCP.

``split_actions`` offers an admin's actions unless ``bridge/exposure.py`` lists them (``DELIVERY_ACTIONS`` need the
delivery opt-in; ``NEVER_EXPOSED_ACTIONS`` and ``ADMIN_PAGE_ACTIONS`` are never offered, each with its reason). So a
new action would reach AI clients unreviewed; this test fails on one until someone decides: an action that sends
messages or writes to an outside system, or that always needs its own page or only downloads a file, goes on one of
those lists; one that changes only this site's data goes on ``REVIEWED`` below.
"""

from django.contrib import admin
from django.test import RequestFactory, TestCase

from apps.mcp_server.services.tools.admin.bridge.exposure import (
    ADMIN_PAGE_ACTIONS,
    DELIVERY_ACTIONS,
    NEVER_EXPOSED_ACTIONS,
    is_exposed,
)
from apps.mcp_server.tests.helpers import make_admin

# Every model: delete_record does what delete_selected does (with a preview).
EVERY_MODEL = frozenset({"delete_selected"})
WITHHELD = frozenset(NEVER_EXPOSED_ACTIONS) | frozenset(ADMIN_PAGE_ACTIONS)
REVIEWED = frozenset(
    {
        # Change only this site's data; a job one of them starts, a plain edit of the same rows starts too.
        ("authn.member", "activate_members"),
        ("authn.member", "deactivate_members"),
        ("cms.customcssrevision", "restore_revision"),
        ("cms.routeredirect", "activate_redirects"),
        ("cms.routeredirect", "deactivate_redirects"),
        ("event.eventregistration", "revoke_login_links_action"),
        ("mail.emailcampaign", "duplicate_campaigns_action"),
        ("mail.emailcampaign", "revoke_login_links_action"),
        ("projects.semester", "publish_selected"),
        ("projects.semester", "unpublish_selected"),
    }
)


class ActionReviewTests(TestCase):
    def setUp(self):
        self.request = RequestFactory().get("/admin/")
        self.request.user = make_admin(is_superuser=True)
        self.actions = {
            model._meta.label_lower: self.names(model_admin)
            for model, model_admin in admin.site._registry.items()
            if is_exposed(model, write=True)
        }

    def names(self, model_admin) -> set[str]:
        """Every action the admin has, also one only ``get_actions`` adds (the export integration's)."""
        base = {name for _func, name, _description in model_admin._get_base_actions()}
        return base | set(model_admin.get_actions(self.request))

    def test_every_action_of_a_writable_model_was_reviewed(self):
        unreviewed = sorted(
            (label, name)
            for label, names in self.actions.items()
            for name in names
            if name not in EVERY_MODEL | WITHHELD and (label, name) not in DELIVERY_ACTIONS | REVIEWED
        )
        self.assertEqual(unreviewed, [], "Review each new admin action for MCP (see this module's docstring).")

    def test_the_lists_name_actions_that_exist(self):
        for label, name in DELIVERY_ACTIONS | REVIEWED:
            with self.subTest(label=label, action=name):
                self.assertIn(name, self.actions.get(label, set()))
        # A withheld name may belong to a model only the dedicated tools reach (the CMS pages' export).
        everywhere = set().union(*(self.names(model_admin) for model_admin in admin.site._registry.values()))
        self.assertLessEqual(EVERY_MODEL | WITHHELD, everywhere)

    def test_every_withheld_action_says_why(self):
        for name, reason in {**NEVER_EXPOSED_ACTIONS, **ADMIN_PAGE_ACTIONS}.items():
            with self.subTest(action=name):
                self.assertTrue(reason.endswith("."), reason)
                from apps.mcp_server.services.operations.framework.registry import OPERATIONS
                from apps.mcp_server.services.tools import all_tools

                targets = set(OPERATIONS) | {tool.name for tool in all_tools()} | {"I2G Admin"}
                self.assertTrue(any(target in reason for target in targets), reason)
