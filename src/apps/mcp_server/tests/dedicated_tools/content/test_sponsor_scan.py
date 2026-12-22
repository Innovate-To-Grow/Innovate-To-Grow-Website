"""D-9: cms_scan_project_sponsors runs the Sponsors list's Scan projects after approval. It only adds (sponsors, their
spellings and years) and reads the database only. As in I2G Admin, a sponsor is never deleted, so a rollback cannot
take a scan back: the call log says so."""

from unittest.mock import patch

from apps.cms.admin.cms.sponsors import SponsorAdmin
from apps.cms.models import Sponsor, SponsorAlias, SponsorYear
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.audit.conflicts import RollbackError
from apps.mcp_server.services.audit.rollback import rollback_call
from apps.mcp_server.services.tools.content.sponsors import NOT_UNDONE

from ...admin_tools.support import AdminToolTestCase, make_project, make_semester


class ScanSponsorsTests(AdminToolTestCase):
    access_level = "full"

    def setUp(self):
        super().setUp()
        semester = make_semester(2025, is_published=True)
        make_project(semester, "Smart irrigation", organization="Acme Robotics")
        make_project(semester, "Solar drying", organization="Beta  Labs")
        self.acme = Sponsor.objects.create(name="Acme Robotics")
        SponsorAlias.objects.create(sponsor=self.acme, spelling="Acme Robotics")

    def test_new_organizations_become_sponsors_listed_under_their_years(self):
        data = self.approved("cms_scan_project_sponsors", {})[1]

        beta = Sponsor.objects.get(name="Beta Labs")
        self.assertEqual((data["organizations"], data["sponsors_created"], data["years_added"]), (2, 1, 2))
        self.assertEqual(data["new_sponsors"], [{"id": str(beta.pk), "name": "Beta Labs"}])
        self.assertEqual(data["more_new_sponsors"], 0)
        years = set(SponsorYear.objects.values_list("sponsor__name", "year"))
        self.assertEqual(years, {("Acme Robotics", 2025), ("Beta Labs", 2025)})
        self.assertIn("1 new sponsor(s), 2 new sponsor year(s)", data["message"])
        call = McpCallLog.objects.latest("created_at")
        self.assertEqual((call.reversibility, call.side_effects), (McpCallLog.Reversibility.IRREVERSIBLE, NOT_UNDONE))

    def test_a_rollback_is_refused_and_the_additions_stay(self):
        self.approved("cms_scan_project_sponsors", {})[1]

        with self.assertRaisesMessage(RollbackError, "cannot be undone"):
            rollback_call(McpCallLog.objects.latest("created_at"), actor=self.admin)

        self.assertEqual(Sponsor.objects.count(), 2)
        self.assertEqual(SponsorYear.objects.count(), 2)

    def test_a_second_scan_adds_nothing_and_changes_nothing(self):
        self.approved("cms_scan_project_sponsors", {})[1]

        data = self.approved("cms_scan_project_sponsors", {})[1]

        self.assertEqual((data["sponsors_created"], data["years_added"], data["new_sponsors"]), (0, 0, []))
        self.assertEqual(McpCallLog.objects.latest("created_at").reversibility, McpCallLog.Reversibility.NONE)

    def test_a_long_list_of_new_sponsors_is_counted_past_the_names_shown(self):
        with patch("apps.mcp_server.services.tools.content.sponsors.LISTED_SPONSORS", 0):
            data = self.approved("cms_scan_project_sponsors", {})[1]

        self.assertEqual((data["new_sponsors"], data["more_new_sponsors"]), ([], 1))

    def test_refusals_add_nothing(self):
        with patch.object(SponsorAdmin, "has_add_permission", return_value=False):
            self.assertIn("does not allow you to add", self.fails("cms_scan_project_sponsors"))
        self.fails("cms_scan_project_sponsors", {"year": 2025})  # it takes no arguments
        self.grant("write")
        self.fails("cms_scan_project_sponsors")

        self.assertEqual(Sponsor.objects.count(), 1)
        self.assertFalse(SponsorYear.objects.exists())
