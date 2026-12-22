"""Profile-image uploads are checked by size, declared type and real signature; stored values decode safely."""

import base64
import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from apps.authn.services.members.accounts import profile_image as service
from apps.authn.services.members.accounts.profile_image import (
    CONTENT_TYPE_ERROR,
    OVERSIZE_ERROR,
    SIGNATURE_ERROR,
    ProfileImageError,
    split_data_uri,
    validate_profile_image,
)

PNG_HEADER = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24


class _Stream:
    """An upload without ``size`` or ``seek``, as a non-Django file-like object may be."""

    def __init__(self, data, content_type):
        self._buffer = io.BytesIO(data)
        self.content_type = content_type

    def read(self):
        return self._buffer.read()


class ValidateProfileImageTests(SimpleTestCase):
    def test_declared_type_outside_the_allow_list_is_rejected(self):
        for content_type in ("text/html", "image/svg+xml", "", "application/octet-stream"):
            with self.subTest(content_type=content_type):
                upload = SimpleUploadedFile("x.png", PNG_HEADER, content_type=content_type)
                with self.assertRaisesMessage(ProfileImageError, CONTENT_TYPE_ERROR):
                    validate_profile_image(upload)

    def test_html_disguised_as_an_image_is_rejected_by_signature(self):
        upload = SimpleUploadedFile("x.png", b"<html><script>alert(1)</script>", content_type="image/png")

        with self.assertRaisesMessage(ProfileImageError, SIGNATURE_ERROR):
            validate_profile_image(upload)

    def test_stored_mime_comes_from_the_bytes_not_the_header(self):
        upload = SimpleUploadedFile("x.jpg", PNG_HEADER, content_type="image/jpeg; charset=binary")

        raw, mime = validate_profile_image(upload)

        self.assertEqual((raw, mime), (PNG_HEADER, "image/png"))

    def test_partially_read_upload_is_rewound_before_and_after_reading(self):
        upload = SimpleUploadedFile("x.png", PNG_HEADER, content_type="image/png")
        upload.read(5)

        raw, _mime = validate_profile_image(upload)

        self.assertEqual(raw, PNG_HEADER)
        self.assertEqual(upload.read(), PNG_HEADER)

    def test_upload_without_size_is_measured_after_reading(self):
        oversized = _Stream(PNG_HEADER + b"\x00" * service.MAX_UPLOAD_BYTES, "image/png")

        with self.assertRaisesMessage(ProfileImageError, OVERSIZE_ERROR):
            validate_profile_image(oversized)

    def test_upload_without_size_or_seek_within_the_limit_is_accepted(self):
        raw, mime = validate_profile_image(_Stream(PNG_HEADER, "IMAGE/PNG"))

        self.assertEqual((raw, mime), (PNG_HEADER, "image/png"))


class SplitDataUriTests(SimpleTestCase):
    def test_data_uri_mime_is_corrected_by_the_bytes(self):
        value = "data:text/html;base64," + base64.b64encode(PNG_HEADER).decode()

        self.assertEqual(split_data_uri(value), (PNG_HEADER, "image/png"))

    def test_unrecognised_bytes_keep_the_declared_or_generic_mime(self):
        payload = base64.b64encode(b"plain bytes").decode()

        self.assertEqual(split_data_uri(f"data:image/png;base64,{payload}"), (b"plain bytes", "image/png"))
        self.assertEqual(split_data_uri(f"data:;base64,{payload}"), (b"plain bytes", "application/octet-stream"))

    def test_bare_base64_from_before_the_data_prefix_is_accepted(self):
        self.assertEqual(split_data_uri(base64.b64encode(PNG_HEADER).decode()), (PNG_HEADER, "image/png"))

    def test_undecodable_or_empty_values_are_errors(self):
        for value in ("abc", "data:image/png;base64,abc", "", None, "data:image/png;base64,"):
            with self.subTest(value=value), self.assertRaises(ProfileImageError):
                split_data_uri(value)
