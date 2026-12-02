"""Export and member-sheet rows agree with the admin: local join time (s01-04), the primary phone (s01-07)."""

from datetime import datetime, timedelta, timezone as dt_timezone
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import load_workbook

from apps.authn.models import ContactPhone
from apps.authn.services.members.export.excel import export_members_to_excel
from apps.authn.services.members.import_.workbook.parsing import parse_date
from apps.authn.services.members.sheet_sync.rows import build_header, build_row

Member = get_user_model()


class ExportRowsTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True, first_name="Pat")
        self.joined = datetime(2024, 3, 11, 0, 30, tzinfo=dt_timezone.utc)
        Member.objects.filter(pk=self.member.pk).update(date_joined=self.joined)
        now = self.joined
        self.verified = ContactPhone.objects.create(member=self.member, phone_number="2095550100", verified=True)
        self.newer = ContactPhone.objects.create(member=self.member, phone_number="2095550199", verified=False)
        ContactPhone.objects.filter(pk=self.verified.pk).update(created_at=now - timedelta(days=900))

    def _export_row(self):
        sheet = load_workbook(BytesIO(export_members_to_excel(Member.objects.prefetch_related("contact_phones", "contact_emails"))))
        rows = list(sheet.active.iter_rows(values_only=True))
        return dict(zip(rows[0], rows[1], strict=False))

    def test_when_started_round_trips_through_the_import_parser(self):
        cell = self._export_row()["When Started"]
        self.assertEqual(parse_date(cell), self.joined)

    def test_export_carries_the_primary_phone(self):
        row = self._export_row()
        self.assertEqual(row["Phone Number"].lstrip("'"), "+12095550100")
        self.assertEqual(row["Phone Verified"], "Yes")

    def test_member_sheet_carries_the_primary_phone(self):
        member = Member.objects.prefetch_related("contact_phones").get(pk=self.member.pk)
        row = dict(zip(build_header(), build_row(member), strict=True))
        self.assertEqual(row["Primary Phone"], "2095550100")
        self.assertEqual(self.member.get_primary_contact_phone().phone_number, "2095550100")
