"""B-S2 guard: every admin action of a model the generic tools can change has been reviewed for MCP.

``exposed_actions`` offers an admin's actions unless ``bridge/exposure.py`` lists them (``DELIVERY_ACTIONS`` need the
delivery opt-in, ``NEVER_EXPOSED_ACTIONS`` are never offered). So a new action would reach AI clients unreviewed; this
test fails on one until someone decides: an action that sends messages or writes to an outside system goes on one of
those lists, one that changes only this site's data goes on ``REVIEWED`` below.
"""

from django.contrib import admin
from django.test import RequestFactory, TestCase

from apps.mcp_server.services.tools.admin.bridge.exposure import DELIVERY_ACTIONS, NEVER_EXPOSED_ACTIONS, is_exposed
from apps.mcp_server.tests.helpers import make_admin

# Every model: delete_record does what delete_selected does (with a preview); export_data is the export integration's
# file download, which run_admin_action does not deliver.
EVERY_MODEL = frozenset({"delete_selected", "export_data"})
REVIEWED = frozenset(
    {
        # Change only this site's data; a job one of them starts, a plain edit of the same rows starts too.
        ("authn.member", "activate_members"),
        ("authn.member", "deactivate_members"),
        ("cms.customcssrevision", "restore_revision"),
        ("cms.routeredirect", "activate_redirects"),
        ("cms.routeredirect", "deactivate_redirects"),
        ("cms.sponsor", "merge_selected"),
        ("event.eventregistration", "revoke_login_links_action"),
        ("mail.emailcampaign", "duplicate_campaigns_action"),
        ("mail.emailcampaign", "revoke_login_links_action"),
        ("projects.semester", "publish_selected"),
        ("projects.semester", "unpublish_selected"),
        # File downloads, which run_admin_action does not deliver either.
        ("authn.member", "export_members_to_excel"),
        ("authn.member", "export_members_to_vcard"),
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
            if name not in EVERY_MODEL | NEVER_EXPOSED_ACTIONS and (label, name) not in DELIVERY_ACTIONS | REVIEWED
        )
        self.assertEqual(unreviewed, [], "Review each new admin action for MCP (see this module's docstring).")

    def test_the_lists_name_actions_that_exist(self):
        for label, name in DELIVERY_ACTIONS | REVIEWED:
            with self.subTest(label=label, action=name):
                self.assertIn(name, self.actions.get(label, set()))
        everywhere = set().union(*self.actions.values())
        self.assertLessEqual(EVERY_MODEL | NEVER_EXPOSED_ACTIONS, everywhere)
