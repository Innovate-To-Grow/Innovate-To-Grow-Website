"""D-17: one long value read whole in chunks of up to 50,000 characters: a record's field (get_record with field) or a
CMS block's data (cms_get_page with block_id). A chunk never pushes a result past the cap, however much JSON escaping
it needs, and counts as one record."""

import json

from apps.cms.models import CMSBlock
from apps.event.models import CurrentProjectSchedule
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.tools.admin.records.chunks import CHUNK_CHARS, CHUNK_JSON_BUDGET

from ...cms_tools.base import make_page
from ..support import AdminToolTestCase, make_project, make_semester


class ChunkedTestCase(AdminToolTestCase):
    access_level = "read"

    def read_all(self, tool: str, arguments: dict) -> tuple[list[str], dict]:
        """Every chunk from offset 0 to the last; the last result."""
        chunks, offset = [], 0
        while offset is not None:
            data = self.ok(tool, {**arguments, "offset": offset})
            self.assertEqual(data["offset"], offset)
            chunks.append(data["chunk"])
            offset = data["next_offset"]
        return chunks, data


class RecordFieldChunkTests(ChunkedTestCase):
    def setUp(self):
        super().setUp()
        self.abstract = "".join(f"{number:06d} " for number in range(18_000))  # 126,000 characters
        self.project = make_project(make_semester(), abstract=self.abstract)
        self.field = {"model": "projects.Project", "pk": str(self.project.pk), "field": "abstract"}

    def test_a_long_field_reads_whole_in_chunks_each_counted_as_one_record(self):
        chunks, last = self.read_all("get_record", self.field)

        self.assertEqual([len(chunk) for chunk in chunks], [CHUNK_CHARS, CHUNK_CHARS, 26_000])
        self.assertEqual("".join(chunks), self.abstract)
        self.assertEqual((last["format"], last["length"], last["field"]), ("text", 126_000, "abstract"))
        self.assertEqual(McpCallLog.objects.latest("created_at").rows_read, 1)

    def test_escaped_characters_make_a_chunk_shorter_so_it_is_never_cut(self):
        self.project.abstract = '"\n\\é' * 30_000  # three of every four characters escape to two
        self.project.save(update_fields=["abstract"])

        chunks, _last = self.read_all("get_record", self.field)

        self.assertGreater(len(chunks), 2)
        self.assertLess(len(chunks[0]), CHUNK_CHARS)
        self.assertTrue(all(len(json.dumps(chunk, ensure_ascii=False)) <= CHUNK_JSON_BUDGET for chunk in chunks))
        self.assertEqual("".join(chunks), self.project.abstract)

    def test_a_field_that_is_not_text_reads_as_its_json(self):
        winners = [{"section": "CAP", "award": "Engineering Award", "winner": "CAP-101: Kiln"}]
        schedule = CurrentProjectSchedule.objects.create(name="Fall showcase", grand_winners=winners)
        arguments = {"model": "event.CurrentProjectSchedule", "pk": str(schedule.pk), "field": "grand_winners"}

        data = self.ok("get_record", arguments)

        self.assertEqual((data["format"], data["next_offset"]), ("json", None))
        self.assertEqual(json.loads(data["chunk"]), winners)

    def test_an_empty_field_is_one_empty_chunk(self):
        self.project.abstract = ""
        self.project.save(update_fields=["abstract"])

        data = self.ok("get_record", self.field)

        self.assertEqual((data["chunk"], data["length"], data["next_offset"]), ("", 0, None))

    def test_bad_arguments_say_what_to_give(self):
        record = {"model": "projects.Project", "pk": str(self.project.pk)}

        self.assertIn("Give 'field' (one of:", self.fails("get_record", {**record, "offset": 0}))
        self.assertIn("abstract", self.fails("get_record", {**record, "field": "summary"}))
        for offset in (-1, "5", 1.5, True):
            self.assertIn("whole number", self.fails("get_record", {**self.field, "offset": offset}))
        self.assertIn("past the end", self.fails("get_record", {**self.field, "offset": 126_001}))

    def test_the_record_is_checked_as_any_read(self):
        message = self.fails("get_record", {**self.field, "pk": "00000000-0000-0000-0000-000000000000"})

        self.assertNotIn("chunk", message)


class BlockChunkTests(ChunkedTestCase):
    def setUp(self):
        super().setUp()
        self.page = make_page("long-read", bodies=())
        self.body = "<p>" + "Lorem ipsum dolor sit amet. " * 3_000 + "</p>"  # about 84,000 characters
        self.block = CMSBlock.objects.create(
            page=self.page, block_type="rich_text", sort_order=0, data={"body_html": self.body}
        )
        self.arguments = {"page_id": str(self.page.pk), "block_id": str(self.block.pk)}

    def test_a_long_block_reads_whole_as_its_json_text(self):
        chunks, last = self.read_all("cms_get_page", self.arguments)

        self.assertEqual(len(chunks), 2)
        self.assertEqual(json.loads("".join(chunks)), {"body_html": self.body})
        self.assertEqual((last["block_id"], last["block_type"]), (str(self.block.pk), "rich_text"))
        self.assertEqual((last["page_id"], last["format"]), (str(self.page.pk), "json"))
        self.assertEqual(McpCallLog.objects.latest("created_at").rows_read, 1)

    def test_bad_arguments_say_what_to_give(self):
        page = {"page_id": str(self.page.pk)}

        self.assertIn("Give 'block_id'", self.fails("cms_get_page", {**page, "offset": 0}))
        self.assertIn("has no block with id", self.fails("cms_get_page", {**page, "block_id": "nope"}))
        self.assertIn("past the end", self.fails("cms_get_page", {**self.arguments, "offset": 10**6}))

    def test_the_whole_page_is_cut_for_length_which_the_block_chunks_get_round(self):
        text, is_error = self.mcp.call_json("cms_get_page", {"page_id": str(self.page.pk)})

        self.assertFalse(is_error)
        self.assertNotIn(self.body, str(text))  # however the cap cuts the page, the block's text is not all there
        self.assertEqual(McpCallLog.objects.latest("created_at").rows_read, 0)
