"""OOXML sniffing reads a bounded central directory: an oversized directory is refused before zipfile parses it,
while real packages (with or without an archive comment) are still recognised."""

import io
import time
import zipfile
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from apps.dynamic_forms.services.uploads.intake import sniff


def package(names, *, comment: bytes = b"") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, b"")
        archive.comment = comment
    return buffer.getvalue()


def uploaded(content: bytes, name: str = "a.docx") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type="application/octet-stream")


class BoundedDirectoryTests(SimpleTestCase):
    def test_a_directory_over_the_budget_is_refused_without_parsing_it(self):
        # 300 entries (far below the entry cap) whose 4,000-character names make a ~1.2 MB directory.
        names = ["[Content_Types].xml", "word/document.xml"] + [
            f"word/{index:04d}" + "x" * 4000 for index in range(300)
        ]
        with patch.object(zipfile.ZipFile, "infolist", side_effect=AssertionError("parsed")) as infolist:
            self.assertFalse(sniff.content_matches(uploaded(package(names)), "docx"))
        infolist.assert_not_called()

    def test_many_tiny_entries_are_refused_quickly(self):
        names = ["[Content_Types].xml", "word/document.xml"] + [str(index) for index in range(60_000)]
        content = package(names)
        started = time.monotonic()
        self.assertFalse(sniff.content_matches(uploaded(content), "docx"))
        self.assertLess(time.monotonic() - started, 0.5)

    def test_real_packages_still_pass_with_an_archive_comment(self):
        names = ["[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml"]
        self.assertTrue(sniff.content_matches(uploaded(package(names), "a.xlsx"), "xlsx"))
        commented = package(names, comment=b"c" * 60_000)
        self.assertTrue(sniff.content_matches(uploaded(commented, "a.xlsx"), "xlsx"))

    def test_the_reader_refuses_an_unbounded_read_past_its_budget(self):
        reader = sniff._BoundedReader(io.BytesIO(b"0123456789"), 4)
        reader.seek(8)
        self.assertEqual(reader.read(), b"89")
        reader.seek(0)
        with self.assertRaises(ValueError):
            reader.read()
        self.assertTrue(reader.seekable())
