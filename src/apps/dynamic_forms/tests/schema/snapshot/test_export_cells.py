from django.test import SimpleTestCase

from apps.dynamic_forms.services.answers import SUFFIX_LABELS, export_cells, export_suffixes

UPLOAD_A = "6f1c2a2e-1111-4a4a-8888-000000000001"
UPLOAD_B = "6f1c2a2e-1111-4a4a-8888-000000000002"


def entry(type_, value, **extra):
    return {"id": "q_x", "type": type_, "label": "Q", "value": value, **extra}


class ExportSuffixTests(SimpleTestCase):
    def test_suffixes_per_type(self):
        self.assertEqual(export_suffixes("full_name"), ("first", "middle", "last"))
        self.assertEqual(export_suffixes("email"), ("", "verified"))
        self.assertEqual(export_suffixes("phone"), ("", "verified"))
        self.assertEqual(export_suffixes("short_text"), ("",))
        self.assertEqual(export_suffixes("retired"), ("",))
        for type_ in ("section", "page_break", "heading", "description", "divider"):
            self.assertEqual(export_suffixes(type_), ())
        self.assertEqual(SUFFIX_LABELS["verified"], "Verified")


class ExportCellTests(SimpleTestCase):
    def test_cells_per_type(self):
        cases = [
            (entry("short_text", "=SUM(A1)", display="=SUM(A1)"), [("", "=SUM(A1)")]),
            (
                entry("full_name", {"first": "Ada", "middle": "", "last": "Lovelace"}),
                [("first", "Ada"), ("middle", ""), ("last", "Lovelace")],
            ),
            (entry("email", "a@b.edu", verified=True), [("", "a@b.edu"), ("verified", "Yes")]),
            (entry("phone", "2095550100", verified=False), [("", "(209) 555-0100"), ("verified", "No")]),
            (entry("checkboxes", ["a", "b"], labels=["A, Inc.", "B"]), [("", "A, Inc.; B")]),
            (entry("checkboxes", ["a"]), [("", "a")]),
            (entry("dropdown", "a", labels=["Alpha"]), [("", "Alpha")]),
            (entry("number", 2.5), [("", 2.5)]),
            (entry("rating", 4), [("", 4)]),
            (entry("linear_scale", 0), [("", 0)]),
            (entry("yes_no", False), [("", "No")]),
            (entry("consent", True), [("", "Yes")]),
            (entry("date", "2026-12-18", display="2026-12-18"), [("", "2026-12-18")]),
            (entry("datetime", "2026-12-18T15:00"), [("", "2026-12-18 15:00 PST")]),
            (entry("retired", "old", display="Old value"), [("", "Old value")]),
        ]
        for snapshot, expected in cases:
            with self.subTest(type=snapshot["type"]):
                self.assertEqual(export_cells(snapshot), expected)

    def test_unanswered_questions_keep_their_columns(self):
        self.assertEqual(export_cells(entry("full_name", None)), [("first", ""), ("middle", ""), ("last", "")])
        self.assertEqual(export_cells(entry("email", None)), [("", ""), ("verified", "")])
        self.assertEqual(export_cells(entry("short_text", None)), [("", "")])

    def test_layout_entries_have_no_cells(self):
        self.assertEqual(export_cells({"id": "l_x", "type": "heading", "value": "x"}), [])

    def test_file_cells_use_names_or_permitted_archive_paths(self):
        files = [{"upload_id": UPLOAD_A, "name": "Proposal.pdf"}, {"upload_id": UPLOAD_B, "name": "Budget.xlsx"}]
        snapshot = entry("file_upload", [UPLOAD_A, UPLOAD_B], files=files)
        self.assertEqual(export_cells(snapshot), [("", "Proposal.pdf; Budget.xlsx")])
        paths = {UPLOAD_A: "Attachments/0001_Ada_Lovelace/Proposal.pdf"}
        self.assertEqual(
            export_cells(snapshot, file_paths=paths),
            [("", "Attachments/0001_Ada_Lovelace/Proposal.pdf; Budget.xlsx (not included)")],
        )
        self.assertEqual(export_cells(entry("file_upload", [UPLOAD_A])), [("", "")])

    def test_malformed_values_stay_readable(self):
        self.assertEqual(
            export_cells(entry("full_name", "Ada Lovelace")), [("first", "Ada Lovelace"), ("middle", ""), ("last", "")]
        )
        self.assertEqual(export_cells(entry("datetime", "bad")), [("", "bad")])
