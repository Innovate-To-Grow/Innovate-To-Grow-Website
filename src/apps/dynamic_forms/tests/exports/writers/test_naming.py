"""Safe archive names: titles, folders, respondent file names, duplicates and path traversal."""

import datetime

from django.test import SimpleTestCase

from apps.dynamic_forms.services.exports.writers.naming import (
    export_file_stem,
    file_name,
    folder_name,
    is_safe_entry,
    title_stem,
    unique_name,
)


class NamingTests(SimpleTestCase):
    def test_title_stem_and_file_stem(self):
        self.assertEqual(title_stem("Project Proposal 2026"), "Project-Proposal-2026")
        self.assertEqual(title_stem("Zoë's  «Café» / Plan!"), "Zoe-s-Cafe-Plan")
        self.assertEqual(title_stem("日本語"), "Form-Responses")
        self.assertEqual(
            export_file_stem("Project Proposal", datetime.date(2026, 12, 18)), "Project-Proposal-2026-12-18"
        )

    def test_folder_names(self):
        self.assertEqual(folder_name(1, "John Smith"), "0001_John_Smith")
        self.assertEqual(folder_name(12345, "Zoë O'Neil"), "12345_Zoe_O_Neil")
        self.assertEqual(folder_name(2, ""), "0002_Guest")
        self.assertEqual(folder_name(3, "../../etc"), "0003_etc")
        self.assertEqual(folder_name(None, "Ann"), "0000_Ann")
        long = folder_name(4, "A" * 200)
        self.assertEqual(len(long), 60)
        self.assertTrue(long.startswith("0004_AAA"))

    def test_file_names_are_sanitized_and_keep_the_stored_extension(self):
        cases = {
            ("Proposal.pdf", "pdf"): "Proposal.pdf",
            ("../../etc/passwd", ""): "passwd",
            ("..\\..\\boot.ini", ""): "boot.ini",
            ("/abs/path/report.PDF", "pdf"): "report.pdf",
            ("report.final", "pdf"): "report.final.pdf",
            ("...", "pdf"): "file.pdf",
            ("CON.txt", "txt"): "_CON.txt",
            ("Résumé  draft (v2).docx", "docx"): "Resume draft (v2).docx",
            ("C:evil.exe", "pdf"): "C_evil.exe.pdf",
            ("", ""): "file",
            ("archive.tar.gz", ""): "archive.tar.gz",
            ("photo", "bad ext"): "photo",
            # The intake stores the file type "jpeg" for both spellings; the respondent's spelling is kept.
            ("photo.jpg", "jpeg"): "photo.jpg",
            ("Photo.JPG", "jpeg"): "Photo.jpg",
            ("scan.jpeg", "jpeg"): "scan.jpeg",
            ("photo.png", "jpeg"): "photo.png.jpeg",
            # A name without an ASCII stem keeps its extension and gets the fallback stem.
            (".pdf", "pdf"): "file.pdf",
            ("名前.pdf", "pdf"): "file.pdf",
            ("..pdf", ""): "file.pdf",
            ("...hidden.docx", "docx"): "hidden.docx",
            ("draft.", "pdf"): "draft.pdf",
            ("notes.final draft", ""): "notes.final draft",
        }
        for (original, extension), expected in cases.items():
            with self.subTest(original=original):
                self.assertEqual(file_name(original, extension), expected)
                self.assertTrue(is_safe_entry(f"Attachments/0001_x/{expected}"))

    def test_duplicates_are_numbered_case_insensitively(self):
        used = set()
        names = [unique_name(name, used) for name in ("Proposal.pdf", "proposal.pdf", "Proposal.pdf", "notes", "notes")]
        self.assertEqual(names, ["Proposal.pdf", "proposal (2).pdf", "Proposal (3).pdf", "notes", "notes (2)"])

    def test_is_safe_entry(self):
        for path in ("", "/abs", "a/../b", "a//b", "a\\b", "C:/x", "./a", ".hidden/x", "a/."):
            with self.subTest(path=path):
                self.assertFalse(is_safe_entry(path))
        self.assertTrue(is_safe_entry("Attachments/0001_Guest/file.pdf"))
