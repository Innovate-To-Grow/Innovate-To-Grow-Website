"""The generated ZIP archives, opened with zipfile: exact entries, folders, duplicates, omissions, sheet paths."""

from apps.dynamic_forms.constants import ScanStatus
from apps.dynamic_forms.tests.exports.support import (
    ExportTestCase,
    publish_items,
    read_csv,
    read_xlsx,
    read_zip,
    respond,
)
from apps.dynamic_forms.tests.helpers import question

PDF = b"%PDF-1.4 proposal"
FILES = {"config": {"allowed_types": ["pdf", "docx", "png"], "max_files": 5}}


class ArchiveTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        self.version = publish_items(
            self.form,
            [
                question("q_title", "short_text", "Project title"),
                question("q_proposal", "file_upload", "Proposal", **FILES),
                question("q_support", "file_upload", "Supporting documents", **FILES),
            ],
        )
        self.john = respond(
            self.form,
            self.version,
            {"q_title": "Solar"},
            label="John Smith",
            files={
                "q_proposal": [("Proposal.pdf", PDF, {})],
                "q_support": [("Proposal.pdf", b"%PDF second", {}), ("../../etc/Supporting-Document.docx", b"PK", {})],
            },
        )
        self.guest = respond(
            self.form,
            self.version,
            {"q_title": '=HYPERLINK("http://evil")'},
            label="",
            files={
                "q_proposal": [("Proposal.pdf", PDF, {"scan_status": ScanStatus.QUARANTINED})],
                "q_support": [
                    ("missing.png", b"\x89PNG", {"store": False}),
                    ("tampered.pdf", PDF, {"sha256": "0" * 64}),
                ],
            },
        )

    def test_complete_zip_structure_and_sheet_paths(self):
        export, content = self.build("complete_zip")

        archive = read_zip(content)
        names = archive.namelist()
        self.assertEqual(
            names,
            [
                "Attachments/0001_John_Smith/Proposal.pdf",
                "Attachments/0001_John_Smith/Proposal (2).pdf",
                "Attachments/0001_John_Smith/Supporting-Document.docx",
                "Responses.xlsx",
                "Responses.csv",
                "Omissions.txt",
            ],
        )
        self.assertEqual(archive.read("Attachments/0001_John_Smith/Proposal.pdf"), PDF)
        self.assertEqual(export.status, "completed")
        self.assertRegex(export.filename, r"^Project-Proposal-\d{4}-\d\d-\d\d\.zip$")
        self.assertEqual(export.size, len(content))
        self.assertEqual(sorted(item["reason"] for item in export.omissions), ["missing", "quarantined", "unreadable"])
        self.assertNotIn("name", export.omissions[0])

        rows = read_csv(archive.read("Responses.csv"))
        header = rows[0]
        proposal, support = header.index("Proposal"), header.index("Supporting documents")
        self.assertEqual(rows[1][proposal], "Attachments/0001_John_Smith/Proposal.pdf")
        self.assertEqual(
            rows[1][support].split("\n"),
            ["Attachments/0001_John_Smith/Proposal (2).pdf", "Attachments/0001_John_Smith/Supporting-Document.docx"],
        )
        self.assertEqual(rows[2][proposal], "[omitted: quarantined]")
        self.assertEqual(rows[2][support].split("\n"), ["[omitted: missing]", "[omitted: unreadable]"])
        self.assertEqual(rows[2][header.index("Project title")], '\'=HYPERLINK("http://evil")')
        for row in rows[1:]:
            for cell in (row[proposal], row[support]):
                for path in filter(None, cell.split("\n")):
                    if not path.startswith("[omitted"):
                        self.assertIn(path, names)

        sheet = read_xlsx(archive.read("Responses.xlsx"))
        xlsx_rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
        self.assertEqual(xlsx_rows[1][proposal], "Attachments/0001_John_Smith/Proposal.pdf")
        self.assertEqual(xlsx_rows[2][support], "[omitted: missing]\n[omitted: unreadable]")

        omissions = archive.read("Omissions.txt").decode()
        self.assertIn("0002_Guest: Proposal.pdf (quarantined)", omissions)
        self.assertIn("0002_Guest: missing.png (missing)", omissions)
        self.assertIn("0002_Guest: tampered.pdf (unreadable)", omissions)

    def test_attachments_zip_has_only_the_files(self):
        export, content = self.build("attachments_zip", scope="selected", response_ids=[str(self.john.pk)])

        names = read_zip(content).namelist()
        self.assertEqual(
            names,
            [
                "Attachments/0001_John_Smith/Proposal.pdf",
                "Attachments/0001_John_Smith/Proposal (2).pdf",
                "Attachments/0001_John_Smith/Supporting-Document.docx",
            ],
        )
        self.assertEqual(export.omissions, [])
        self.assertEqual((export.processed, export.total), (1, 1))

    def test_jpeg_files_keep_the_spelling_the_respondent_used(self):
        # The upload intake stores the file type "jpeg" for a ".jpg" name; neither name gains a second extension.
        photos = respond(
            self.form,
            self.version,
            {},
            label="Ann Lee",
            files={
                "q_proposal": [("photo.jpg", b"\xff\xd8\xff jpg", {"extension": "jpeg"})],
                "q_support": [("scan.JPEG", b"\xff\xd8\xff jpeg", {"extension": "jpeg"})],
            },
        )
        _export, content = self.build("complete_zip", scope="selected", response_ids=[str(photos.pk)])

        archive = read_zip(content)
        self.assertEqual(
            [name for name in archive.namelist() if name.startswith("Attachments/")],
            ["Attachments/0003_Ann_Lee/photo.jpg", "Attachments/0003_Ann_Lee/scan.jpeg"],
        )
        row = read_csv(archive.read("Responses.csv"))[1]
        self.assertIn("Attachments/0003_Ann_Lee/photo.jpg", row)

    def test_guest_folder_fallback_and_no_files(self):
        unnamed = respond(
            self.form, self.version, {}, respondent_label="", files={"q_proposal": [("Plan.pdf", PDF, {})]}
        )
        empty = respond(self.form, self.version, {"q_title": "No files"})
        _export, content = self.build(
            "attachments_zip", scope="selected", response_ids=[str(unnamed.pk), str(empty.pk), "not-a-uuid"]
        )

        self.assertEqual(read_zip(content).namelist(), ["Attachments/0003_Guest/Plan.pdf"])
