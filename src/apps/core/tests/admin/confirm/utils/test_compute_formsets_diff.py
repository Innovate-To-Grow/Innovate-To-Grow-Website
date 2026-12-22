"""Inline-row diffs on the confirmation page: added, changed and removed rows, secrets masked, untouched rows hidden."""

from types import SimpleNamespace

from django import forms
from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.cms.models import CMSEmbedAllowedHost
from apps.core.admin.confirmation.diff import compute_delete_diff, compute_formsets_diff
from apps.core.admin.confirmation.post_data import REDACTED


class RowForm(forms.Form):
    id = forms.CharField(required=False)
    hostname = forms.CharField()
    note = forms.CharField(required=False)
    pin = forms.CharField(required=False, widget=forms.PasswordInput)
    DELETE = forms.BooleanField(required=False)


def _row(instance, data, initial=None):
    form = RowForm(data=data, initial=initial or {})
    form.is_valid()
    form.instance = instance
    return form


def _formset(*forms_):
    return SimpleNamespace(model=CMSEmbedAllowedHost, prefix="hosts", forms=list(forms_))


class ComputeFormsetsDiffTest(TestCase):
    def setUp(self):
        self.saved = CMSEmbedAllowedHost.objects.create(hostname="kept.example.com", is_active=True)

    def test_no_formsets_yield_no_rows(self):
        self.assertEqual(compute_formsets_diff(None), [])
        self.assertEqual(compute_formsets_diff([]), [])

    def test_an_added_row_lists_its_values_and_masks_secrets(self):
        new = CMSEmbedAllowedHost(hostname="new.example.com")
        form = _row(new, {"hostname": "new.example.com", "note": "hi", "pin": "1234"})

        [row] = compute_formsets_diff([_formset(form)])

        self.assertEqual(row["field"], "hosts-add")
        self.assertEqual(row["old_value"], "-")
        self.assertIn("hostname=new.example.com", row["new_value"])
        self.assertIn(f"pin={REDACTED}", row["new_value"])
        self.assertNotIn("1234", row["new_value"])
        self.assertNotIn("DELETE", row["new_value"])
        self.assertTrue(row["label"].endswith("(added)"))

    def test_a_changed_row_lists_only_the_changed_fields(self):
        initial = {"hostname": "kept.example.com", "note": "old"}
        form = _row(self.saved, {"hostname": "kept.example.com", "note": "new"}, initial=initial)

        [row] = compute_formsets_diff([_formset(form)])

        self.assertEqual(row["field"], "hosts-change")
        self.assertEqual(row["old_value"], "note")
        self.assertEqual(row["new_value"], "note=new")
        self.assertIn("kept.example.com", row["label"])

    def test_a_removed_saved_row_is_reported(self):
        form = _row(self.saved, {"hostname": "kept.example.com", "DELETE": "on"})

        [row] = compute_formsets_diff([_formset(form)])

        self.assertEqual(row["field"], "hosts-delete")
        self.assertEqual(row["old_value"], str(self.saved))
        self.assertEqual(row["new_value"], "-")

    def test_removing_a_row_that_was_never_saved_is_not_a_change(self):
        unsaved = CMSEmbedAllowedHost(hostname="draft.example.com")
        form = _row(unsaved, {"hostname": "draft.example.com", "DELETE": "on"})

        self.assertEqual(compute_formsets_diff([_formset(form)]), [])

    def test_untouched_invalid_and_empty_rows_are_skipped(self):
        initial = {"hostname": "kept.example.com"}
        untouched = _row(self.saved, {"hostname": "kept.example.com"}, initial=initial)
        empty = RowForm()  # never validated: no cleaned_data
        blank = _row(self.saved, {"hostname": "kept.example.com"})
        blank.cleaned_data = {}

        self.assertEqual(compute_formsets_diff([_formset(untouched, empty, blank)]), [])

    def test_an_added_row_with_only_blank_fields_shows_a_dash(self):
        new = CMSEmbedAllowedHost(hostname="x.example.com")
        form = _row(new, {"hostname": "x.example.com"})
        form.cleaned_data = {"id": "", "DELETE": False}

        [row] = compute_formsets_diff([_formset(form)])

        self.assertEqual(row["new_value"], "-")


class ComputeDeleteDiffSecretsTest(TestCase):
    def test_a_password_hash_is_never_shown_on_the_delete_page(self):
        member = get_user_model().objects.create_user(password="not-a-real-password-1", first_name="Del")

        diff = {row["field"]: row["value"] for row in compute_delete_diff(member)}

        self.assertEqual(diff["password"], REDACTED)
        self.assertNotIn(member.password, diff.values())
        self.assertEqual(diff["first_name"], "Del")
