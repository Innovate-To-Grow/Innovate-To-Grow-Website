"""An edit between planning and streaming must never leave a row without its version or columns."""

from unittest.mock import patch

from apps.dynamic_forms.services.answers import build_answers_snapshot
from apps.dynamic_forms.services.exports.jobs.errors import SelectionChanged
from apps.dynamic_forms.services.exports.jobs.responses import load_selection
from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, read_csv, read_xlsx, respond
from apps.dynamic_forms.tests.helpers import question

LOAD = "apps.dynamic_forms.services.exports.jobs.execute.load_selection"


class VersionChangeTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        v1 = publish_items(self.form, [question()])
        self.response = respond(self.form, v1, {"q_title": "Original"})
        self.v2 = publish_items(self.form, [question(), question("q_new", label="New answer")])

    def select_then_edit(self, export):
        selection = load_selection(export)
        if self.response.version_id != self.v2.pk:
            self.response.version = self.v2
            self.response.revision += 1
            self.response.answers = build_answers_snapshot(
                self.v2.schema["items"], {"q_title": "Updated", "q_new": "More info"}
            )
            self.response.save(update_fields=["version", "revision", "answers"])
        return selection

    def check_rebuild(self, fmt):
        with patch(LOAD, side_effect=self.select_then_edit) as select:
            export, content = self.build(fmt)
        self.assertEqual(select.call_count, 2)
        self.assertEqual((export.status, export.processed), ("completed", 1))
        header, row = read_csv(content) if fmt == "csv" else list(read_xlsx(content).values)
        self.assertEqual(str(row[header.index("Form version")]), "2")
        self.assertEqual(row[header.index("New answer")], "More info")

    def test_csv_rebuilds_for_the_new_version(self):
        self.check_rebuild("csv")

    def test_xlsx_rebuilds_for_the_new_version(self):
        self.check_rebuild("xlsx")

    def test_continuous_changes_defer_to_the_worker_after_one_rebuild(self):
        with patch(
            "apps.dynamic_forms.services.exports.jobs.execute.build_artifact", side_effect=SelectionChanged
        ) as build:
            with self.assertRaises(SelectionChanged):
                self.build()
        self.assertEqual(build.call_count, 2)
