"""The read tools that hand out records count them against the Admin's hourly records budget (``view-mcp-rows``, stored
on each call's log row), and search_records pages no deeper than ``MAX_OFFSET``: a grant cannot page whole tables out
to an AI vendor. The budget is the paging cap plus one page, so a pager reaches the last page (D-14)."""

from apps.authn.models import ContactEmail, Member
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.tools.admin.records.search import MAX_LIMIT, MAX_OFFSET
from apps.projects.models import Project

from ..support import AdminToolTestCase, make_project, make_semester


class RowsCountedTests(AdminToolTestCase):
    access_level = "read"

    def setUp(self):
        super().setUp()
        self.semester = make_semester(2025, 2)
        make_project(self.semester, "Smart irrigation")
        make_project(self.semester, "Solar drying")
        make_semester(2024, 1)

    def last_count(self) -> int:
        call = McpCallLog.objects.latest("created_at")
        self.assertEqual((call.connection, call.actor), (self.connection, self.admin))
        return call.rows_read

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


class PagingBudgetTests(AdminToolTestCase):
    """R2-F-11: a sequential pager used to spend the whole budget before the last page, then stall on single reads."""

    access_level = "read"

    def test_a_pager_reads_every_page_to_the_cap_then_only_single_records(self):
        semester = make_semester(2025, 2)
        Project.objects.bulk_create(
            Project(semester=semester, project_title=f"Project {index:04d}") for index in range(MAX_OFFSET + 100)
        )
        page = {"model": "projects.Project", "ordering": ["project_title"], "limit": MAX_LIMIT}

        for offset in range(0, MAX_OFFSET + 1, MAX_LIMIT):
            rows = self.ok("search_records", {**page, "offset": offset})["results"]
            self.assertEqual(len(rows), MAX_LIMIT, offset)

        message = self.fails("search_records", {**page, "offset": 0})
        self.assertIn("hourly share of records", message)
        record = self.ok("get_record", {"model": "projects.Project", "pk": rows[0]["pk"]})
        self.assertEqual(record["record"]["project_title"], "Project 1000")
        self.assertEqual(
            sum(McpCallLog.objects.filter(actor=self.admin).values_list("rows_read", flat=True)),
            MAX_OFFSET + MAX_LIMIT + 1,
        )
