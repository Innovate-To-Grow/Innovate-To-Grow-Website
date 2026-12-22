"""Export cells and the confirmation diff hold plain, readable values (file names, local time, M2M members)."""

from datetime import UTC, datetime

from django import forms
from django.contrib import admin
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.authn.models import Member
from apps.cms.admin import CMSAssetAdmin
from apps.cms.models import CMSAsset
from apps.core.admin.confirmation.diff import compute_change_diff
from apps.mail.models.sms.campaign import SmsCampaign


class ExportValueTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_datetime_is_exported_in_local_time(self):
        model_admin = CMSAssetAdmin(CMSAsset, admin.site)
        asset = CMSAsset(name="a", file="cms/assets/a.png", created_at=datetime(2026, 11, 30, 3, 15, tzinfo=UTC))
        self.assertEqual(model_admin.get_export_value(asset, "created_at"), "2026-11-29 19:15:00")

    def test_file_field_exports_its_name(self):
        model_admin = CMSAssetAdmin(CMSAsset, admin.site)
        asset = CMSAsset(name="a", file="cms/assets/a.png")
        self.assertEqual(model_admin.get_export_value(asset, "file"), "cms/assets/a.png")

    def test_xlsx_export_of_asset_succeeds(self):
        staff = Member.objects.create_user(email="export-admin@example.com", password="x-Password-123")
        staff.is_staff = True
        staff.save()
        self.client.force_login(staff)
        asset = CMSAsset.objects.create(name="Asset", file="cms/assets/asset.png")
        response = self.client.post(
            reverse("admin:cms_cmsasset_changelist"),
            {
                "action": "export_data",
                "_selected_action": [str(asset.pk)],
                "export_confirm": "1",
                "export_format": "xlsx",
                "export_fields": ["name", "file"],
            },
        )
        self.assertEqual(response.status_code, 200)


class ManyToManyDiffTests(TestCase):
    def test_old_value_lists_previous_members(self):
        old = Member.objects.create_user(email="old-member@example.com", password="x-Password-123")
        new = Member.objects.create_user(email="new-member@example.com", password="x-Password-123")
        campaign = SmsCampaign.objects.create(name="Campaign")
        campaign.selected_members.add(old)

        class Form(forms.ModelForm):
            class Meta:
                model = SmsCampaign
                fields = ("selected_members",)

        form = Form({"selected_members": [str(new.pk)]}, instance=campaign)
        self.assertTrue(form.is_valid(), form.errors)
        diff = compute_change_diff(SmsCampaign, campaign.pk, form)
        self.assertNotIn("None", diff[0]["old_value"])
        self.assertIn(str(old), diff[0]["old_value"])
