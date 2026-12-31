"""``GET /dynamic-forms/<slug>/``: the public, cacheable definition of a published form."""

from datetime import timedelta

from django.utils import timezone

from apps.dynamic_forms.constants import LifecycleState
from apps.dynamic_forms.models import DynamicForm, DynamicFormResponse, DynamicFormVersion
from apps.dynamic_forms.services.lifecycle import publish
from apps.dynamic_forms.tests.api.support import FormApiTestCase
from apps.dynamic_forms.tests.helpers import make_form, make_member, make_page, place_form


class DefinitionTests(FormApiTestCase):
    def test_open_form_returns_the_published_version_and_public_settings(self):
        form, version = self.publish(settings={"confirmation": {"type": "message", "message": "For respondents only"}})
        form.description = "Tell us about it."
        form.save()

        response = self.client.get(self.url(form) + "?fresh=123")

        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertEqual(data["id"], str(form.pk))
        self.assertEqual(data["status"], "open")
        self.assertEqual(data["status_reason"], "")
        self.assertEqual(data["version"], {"id": str(version.pk), "number": 1})
        self.assertEqual([item["id"] for item in data["items"]], ["sec_intro", "q_title", "q_summary", "q_track"])
        self.assertEqual(data["access"], {"mode": "public", "requires_login": False, "allowed_email_domains": []})
        self.assertEqual(
            data["settings"],
            {
                "confirmation_type": "message",
                "allow_save_resume": False,
                "allow_response_editing": False,
                "edit_window_hours": 72,
                "max_total_upload_mb": 50,
                "submission_limit_mode": "multiple",
                "submission_limit_field_id": None,
            },
        )
        self.assertEqual(data["standalone_url"], f"/forms/{form.slug}")
        self.assertEqual(response["Cache-Control"], "public, max-age=15, stale-while-revalidate=15")
        self.assertTrue(response["ETag"])
        for private in ("draft_schema", "draft_settings", "owner", "grants", "responses", "max_responses"):
            self.assertNotIn(private, data)

    def test_etag_revalidation_answers_not_modified(self):
        form, _version = self.publish()
        first = self.client.get(self.url(form))
        second = self.client.get(self.url(form), HTTP_IF_NONE_MATCH=first["ETag"])
        self.assertEqual(second.status_code, 304)

    def test_draft_edits_never_change_the_published_definition(self):
        form, _version = self.publish()
        published = (form.title, form.description)
        form.draft_schema = {"items": []}
        form.title = "Renamed"
        form.description = "Rewritten for the next version."
        form.save()
        data = self.client.get(self.url(form)).data
        self.assertEqual(len(data["items"]), 4)
        self.assertEqual((data["title"], data["description"]), published)

    def test_a_new_title_and_description_reach_respondents_with_the_next_publish(self):
        form, _version = self.publish()
        DynamicForm.objects.filter(pk=form.pk).update(title="Renamed", description="New text.")
        publish(DynamicForm.objects.get(pk=form.pk), None, expected_revision=None)
        data = self.client.get(self.url(form)).data
        self.assertEqual((data["title"], data["description"], data["version"]["number"]), ("Renamed", "New text.", 2))

    def test_a_version_published_before_titles_were_versioned_uses_the_form_row(self):
        form, version = self.publish()
        DynamicFormVersion.objects.filter(pk=version.pk).update(schema={"items": version.schema["items"]})
        DynamicForm.objects.filter(pk=form.pk).update(title="Row title")
        self.assertEqual(self.client.get(self.url(form)).data["title"], "Row title")

    def test_unknown_and_never_published_forms_are_404(self):
        draft = make_form()
        for slug in (draft.slug, "no-such-form"):
            response = self.client.get(f"/dynamic-forms/{slug}/")
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.data["code"], "not_found")
            self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_a_published_form_reset_to_draft_by_hand_is_404(self):
        form, _version = self.publish()
        DynamicForm.objects.filter(pk=form.pk).update(lifecycle_state=LifecycleState.DRAFT)
        self.assertEqual(self.client.get(self.url(form)).status_code, 404)

    def test_items_are_only_listed_while_open(self):
        now = timezone.now()
        cases = (
            ({"lifecycle_state": LifecycleState.CLOSED}, "closed", "manual"),
            ({"lifecycle_state": LifecycleState.ARCHIVED}, "archived", "archived"),
            ({"opens_at": now + timedelta(days=1)}, "scheduled", "not_open"),
            ({"closes_at": now - timedelta(minutes=1)}, "closed", "deadline"),
        )
        for changes, status, reason in cases:
            with self.subTest(status=status, reason=reason):
                form, _version = self.publish(closed_message="Thanks, we are full.")
                DynamicForm.objects.filter(pk=form.pk).update(**changes)
                data = self.client.get(self.url(form)).data
                self.assertEqual((data["status"], data["status_reason"]), (status, reason))
                self.assertEqual(data["items"], [])
                self.assertEqual(data["closed_message"], "Thanks, we are full.")

    def test_capacity_closes_the_form(self):
        form, version = self.publish(max_responses=1)
        DynamicFormResponse.objects.create(form=form, version=version, status="submitted", number=1)
        data = self.client.get(self.url(form)).data
        self.assertEqual((data["status"], data["status_reason"]), ("closed", "capacity"))

    def test_restricted_access_lists_the_domains_and_standalone_can_be_off(self):
        form, _version = self.publish(
            access_mode="restricted", allowed_email_domains=["ucmerced.edu"], allow_standalone_page=False
        )
        data = self.client.get(self.url(form)).data
        self.assertEqual(
            data["access"], {"mode": "restricted", "requires_login": True, "allowed_email_domains": ["ucmerced.edu"]}
        )
        self.assertIsNone(data["standalone_url"])

    def test_the_definition_is_identical_for_signed_in_visitors(self):
        form, _version = self.publish()
        anonymous = self.client.get(self.url(form))
        self.client.force_authenticate(make_member(email="viewer@example.com"))
        signed_in = self.client.get(self.url(form))
        self.assertEqual(anonymous.data, signed_in.data)
        self.assertEqual(anonymous["ETag"], signed_in["ETag"])

    def test_live_url_names_the_first_published_page_that_places_the_form(self):
        form, _version = self.publish(allow_standalone_page=False)
        self.assertIsNone(self.client.get(self.url(form)).data["live_url"])

        place_form(form, make_page(route="/archive", status="draft"))
        self.assertIsNone(self.client.get(self.url(form)).data["live_url"])

        partners = make_page(route="/partners")
        place_form(form, partners, sort_order=4)
        place_form(form, partners, sort_order=2)
        place_form(form, make_page(route="/zeta"))
        data = self.client.get(self.url(form)).data
        self.assertEqual(data["live_url"], f"/partners#dynamic-form-{form.slug}-2")
        self.assertIsNone(data["standalone_url"])
