"""The read tools that hand out records count them against the connection's hourly records budget (``view-mcp-rows``),
and search_records pages no deeper than ``MAX_OFFSET``: a grant cannot page whole tables out to an AI vendor."""

from unittest.mock import patch

from apps.authn.models import ContactEmail, Member
from apps.mcp_server.services.tools.admin.records.search import MAX_OFFSET

from ..support import AdminToolTestCase, make_project, make_semester

COUNTED = "apps.mcp_server.services.tools.core.runner.count_read_rows"


class RowsCountedTests(AdminToolTestCase):
    access_level = "read"

    def setUp(self):
        super().setUp()
        self.semester = make_semester(2025, 2)
        make_project(self.semester, "Smart irrigation")
        make_project(self.semester, "Solar drying")
        make_semester(2024, 1)
        counted = patch(COUNTED)
        self.counted = counted.start()
        self.addCleanup(counted.stop)

    def last_count(self) -> int:
        connection, rows = self.counted.call_args.args
        self.assertEqual(connection, self.connection)
        return rows

    def test_search_records_counts_the_rows_it_returns(self):
        self.ok("search_records", {"model": "projects.Semester"})
        self.assertEqual(self.last_count(), 2)

        self.ok("search_records", {"model": "projects.Semester", "limit": 1})
        self.assertEqual(self.last_count(), 1)

    def test_get_record_counts_the_record_and_its_inline_rows(self):
        data = self.ok("get_record", {"model": "projects.Semester", "pk": str(self.semester.pk)})

        self.assertEqual(sum(len(inline["rows"]) for inline in data["inlines"]), 2)
        self.assertEqual(self.last_count(), 3)

    def test_member_reads_count_each_member(self):
        member = Member.objects.create_user(first_name="Robin", password="pw-Member-1!", is_active=True)
        ContactEmail.objects.create(member=member, email_address="robin@example.com", email_type="primary")

        self.assertEqual(len(self.ok("find_members", {"query": "Robin"})["members"]), 1)
        self.assertEqual(self.last_count(), 1)
        self.ok("get_member", {"member_id": str(member.pk)})
        self.assertEqual(self.last_count(), 1)

    def test_reads_of_no_records_count_nothing(self):
        self.ok("list_models")

        self.assertEqual(self.last_count(), 0)

    def test_paging_stops_at_the_offset_cap(self):
        self.ok("search_records", {"model": "projects.Semester", "offset": MAX_OFFSET})

        message = self.fails("search_records", {"model": "projects.Semester", "offset": MAX_OFFSET + 1})

        self.assertIn(f"'offset' must be a whole number from 0 to {MAX_OFFSET}.", message)
