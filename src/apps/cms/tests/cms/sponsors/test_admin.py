from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.cms.models import Sponsor, SponsorAlias, SponsorYear
from apps.cms.services.pages.sponsors.wall_locks import SponsorWallConflict
from apps.event.tests.helpers import make_admin

from .helpers import past_project


class SponsorAdminTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client.force_login(make_admin(email="sponsor-admin@example.com"))
        self.changelist = reverse("admin:cms_sponsor_changelist")

    def test_the_scan_button_adds_sponsors_on_post_only(self):
        past_project("Foo Inc", year=2024)

        self.client.get(reverse("admin:cms_sponsor_scan"))
        self.assertFalse(Sponsor.objects.exists())

        response = self.client.post(reverse("admin:cms_sponsor_scan"), follow=True)
        self.assertRedirects(response, self.changelist)
        self.assertContains(response, "1 new sponsor(s), 1 new sponsor year(s)")
        self.assertContains(response, "Scan projects")
        self.assertEqual(Sponsor.objects.get().name, "Foo Inc")

    def test_the_list_filters_render(self):
        sponsor = Sponsor.objects.create(name="Foo")
        SponsorYear.objects.create(sponsor=sponsor, year=2024, is_hidden=True)
        for query in ("", "?has_logo=no", "?has_logo=yes", "?year=2024", "?q=foo"):
            with self.subTest(query=query):
                self.assertEqual(self.client.get(self.changelist + query).status_code, 200)
        self.assertContains(self.client.get(self.changelist), "<s>2024</s>", html=True)

    def test_merge_asks_which_sponsor_to_keep_then_merges(self):
        keep = Sponsor.objects.create(name="Foo Inc")
        other = Sponsor.objects.create(name="Foo Incorporated")
        SponsorAlias.objects.create(sponsor=other, spelling="Foo Incorporated")
        selection = {"action": "merge_selected", "_selected_action": [str(keep.pk), str(other.pk)]}

        response = self.client.post(self.changelist, selection)
        self.assertContains(response, "Choose the sponsor to keep")
        self.assertEqual(Sponsor.objects.count(), 2)

        response = self.client.post(self.changelist, {**selection, "confirm_merge": "1", "target": str(keep.pk)})
        self.assertRedirects(response, self.changelist)
        self.assertEqual(list(Sponsor.objects.values_list("name", flat=True)), ["Foo Inc"])
        self.assertEqual(keep.aliases.get().spelling, "Foo Incorporated")

    def test_merge_needs_two_sponsors(self):
        only = Sponsor.objects.create(name="Foo")
        response = self.client.post(
            self.changelist, {"action": "merge_selected", "_selected_action": [str(only.pk)]}, follow=True
        )
        self.assertContains(response, "Select at least two sponsors to merge.")

    def test_concurrent_wall_save_leaves_the_admin_merge_unapplied(self):
        keep, other = [Sponsor.objects.create(name=name) for name in ("A", "B")]
        alias = SponsorAlias.objects.create(sponsor=other, spelling="B")
        selection = {
            "action": "merge_selected",
            "_selected_action": [str(keep.pk), str(other.pk)],
            "confirm_merge": "1",
            "target": str(keep.pk),
        }
        with patch(
            "apps.cms.services.pages.sponsors.merge.guard_wall_merge",
            side_effect=SponsorWallConflict("Sponsor walls are being edited."),
        ):
            response = self.client.post(self.changelist, selection, follow=True)

        self.assertContains(response, "Nothing was merged.")
        alias.refresh_from_db()
        self.assertEqual(alias.sponsor_id, other.pk)
        self.assertTrue(Sponsor.objects.filter(pk=other.pk).exists())

    def test_a_sponsor_is_edited_with_its_years_and_spellings_inline(self):
        sponsor = Sponsor.objects.create(name="Foo")
        url = reverse("admin:cms_sponsor_change", args=[sponsor.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        data = {
            "name": "Foo Renamed",
            "website": "https://foo.example",
            "years-TOTAL_FORMS": "1",
            "years-INITIAL_FORMS": "0",
            "years-0-year": "2021",
            "aliases-TOTAL_FORMS": "1",
            "aliases-INITIAL_FORMS": "0",
            "aliases-0-spelling": "Foo Co",
        }
        response = self.client.post(url, data)
        self.assertEqual(
            response.status_code, 302, getattr(response, "context", None) and response.context.get("errors")
        )
        sponsor.refresh_from_db()
        self.assertEqual(sponsor.name, "Foo Renamed")
        self.assertEqual(list(sponsor.years.values_list("year", "source")), [(2021, "manual")])
        self.assertEqual(sponsor.aliases.get().normalized_name, "foo co")


class SponsorAdminEditTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client.force_login(make_admin(email="sponsor-editor@example.com"))

    def _form(self, **extra):
        data = {
            "name": "Acme Corp",
            "website": "",
            "years-TOTAL_FORMS": "0",
            "years-INITIAL_FORMS": "0",
            "aliases-TOTAL_FORMS": "0",
            "aliases-INITIAL_FORMS": "0",
        }
        return {**data, **extra}

    def test_a_sponsor_added_by_hand_gets_its_name_as_a_spelling(self):
        response = self.client.post(reverse("admin:cms_sponsor_add"), self._form())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SponsorAlias.objects.get().normalized_name, "acme corp")

    def test_two_rows_with_the_same_spelling_are_a_form_error(self):
        response = self.client.post(
            reverse("admin:cms_sponsor_add"),
            self._form(
                **{"aliases-TOTAL_FORMS": "2", "aliases-0-spelling": "Foo, Inc.", "aliases-1-spelling": "foo inc"}
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Another row already has this spelling")
        self.assertFalse(Sponsor.objects.exists())

    def test_sponsors_are_hidden_not_deleted(self):
        sponsor = Sponsor.objects.create(name="Foo")
        response = self.client.post(reverse("admin:cms_sponsor_delete", args=[sponsor.pk]), {"post": "yes"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Sponsor.objects.filter(pk=sponsor.pk).exists())
