"""Share notes: length caps and HTML sanitization on create and update. details_text is read-only."""

from apps.projects.models import PastProjectShare
from apps.projects.serializers.past_project_share import NOTE_MAX_LENGTH, sanitize_details_text

from ..shares.share_helpers import PastProjectShareTestCase, sample_payload, sample_row


class PastProjectShareContentTests(PastProjectShareTestCase):
    """Share notes: length caps and HTML sanitization on create and update. details_text is read-only."""

    def test_note_keeps_only_share_markers_and_the_original_link_attributes(self):
        note = (
            '<div data-past-project-note-curation="project-summary"><div data-past-project-key="T01">'
            '<mark>Team</mark><br><a href="/past-projects/project/1">Details</a></div></div>'
        )
        cleaned = sanitize_details_text(note.replace("<mark>", '<mark data-past-project-key="wrong">'))
        self.assertHTMLEqual(cleaned, note)
        self.assertEqual(sanitize_details_text(cleaned), cleaned)

    def test_note_drops_script_and_style_contents_and_disallowed_link_schemes(self):
        note = '<script>hidden()</script><style>p{color:red}</style><a href="data:text/plain,hidden">Text</a>'
        self.assertEqual(sanitize_details_text(note), "<a>Text</a>")

    def test_note_optional_blank(self):
        response = self.client.post("/projects/past-shares/", sample_payload(), format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["note"], "")
        self.assertEqual(response.data["details_text"], "")
        share = PastProjectShare.objects.get(pk=response.data["id"])
        self.assertEqual(share.note, "")
        self.assertEqual(share.details_text, "")

    def test_details_text_is_not_accepted_on_create(self):
        response = self.client.post(
            "/projects/past-shares/", sample_payload(details_text="<b>Client text</b>"), format="json"
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["details_text"], "")
        self.assertEqual(PastProjectShare.objects.get(pk=response.data["id"]).details_text, "")

    def test_note_is_sanitized_but_preserves_safe_individual_links(self):
        response = self.client.post(
            "/projects/past-shares/",
            sample_payload(
                note=(
                    "<strong>Project 1</strong>"
                    '<a href="/past-projects/project/11111111-1111-4111-8111-111111111111">Individual Link</a>'
                    '<a href="javascript:alert(1)">bad</a>'
                ),
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertIn(
            '<a href="/past-projects/project/11111111-1111-4111-8111-111111111111">Individual Link</a>',
            response.data["note"],
        )
        self.assertNotIn("javascript:", response.data["note"])

    def test_patch_keeps_the_stored_details_text(self):
        share = PastProjectShare.objects.create(
            name="Mine", rows=[sample_row()], details_text="<b>Saved details</b>", created_by=self.member
        )

        response = self.client.patch(
            f"/projects/past-shares/{share.pk}/",
            {"details_text": "x" * 3_000, "version": share.version},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["details_text"], "<b>Saved details</b>")
        share.refresh_from_db()
        self.assertEqual(share.details_text, "<b>Saved details</b>")

    def test_note_at_cap_is_accepted(self):
        note = "x" * NOTE_MAX_LENGTH

        response = self.client.post(
            "/projects/past-shares/",
            sample_payload(note=note),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.data["note"]), NOTE_MAX_LENGTH)

    def test_note_length_validation(self):
        response = self.client.post(
            "/projects/past-shares/",
            sample_payload(note="x" * (NOTE_MAX_LENGTH + 1)),
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("note", response.data)

    def test_note_round_trips_rich_text(self):
        # The share-level note is rich text; allowlisted emphasis persists through create + GET.
        response = self.client.post(
            "/projects/past-shares/",
            sample_payload(note="<strong>Review</strong> these <mark>finalists</mark>"),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["note"], "<strong>Review</strong> these <mark>finalists</mark>")
        share = PastProjectShare.objects.get(pk=response.data["id"])
        self.assertEqual(share.note, "<strong>Review</strong> these <mark>finalists</mark>")

    def test_note_preserves_curation_block_marker(self):
        response = self.client.post(
            "/projects/past-shares/",
            sample_payload(
                note='<div data-past-project-note-curation="project-summary"><strong>Project 1</strong></div>'
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertIn('data-past-project-note-curation="project-summary"', response.data["note"])
        share = PastProjectShare.objects.get(pk=response.data["id"])
        self.assertIn('data-past-project-note-curation="project-summary"', share.note)

    def test_note_is_sanitized_on_create(self):
        response = self.client.post(
            "/projects/past-shares/",
            sample_payload(
                note='<mark>Keep</mark><script>alert(1)</script><b>bold</b><span onclick="x">drop</span>',
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        stored = response.data["note"]
        # Allowlisted markup survives; script/span and event handlers are stripped.
        self.assertIn("<mark>Keep</mark>", stored)
        self.assertIn("<b>bold</b>", stored)
        self.assertNotIn("<script", stored)
        self.assertNotIn("onclick", stored)
        self.assertNotIn("<span", stored)
        share = PastProjectShare.objects.get(pk=response.data["id"])
        self.assertNotIn("<script", share.note)

    def test_note_strips_dangerous_attributes_from_allowed_tags(self):
        # The allowlist permits <a href> and <div data-past-project-note-curation>; an event-handler
        # or style on those *allowed* tags must still be stripped (the existing onclick test only
        # covers a disallowed <span>, which is unwrapped). This pins the tight per-tag
        # attribute allowlist so a future widening of DETAILS_ALLOWED_ATTRIBUTES is caught.
        response = self.client.post(
            "/projects/past-shares/",
            sample_payload(
                note=(
                    '<a href="/past-projects/project/x" onclick="steal()" target="_blank" style="x">link</a>'
                    '<div data-past-project-note-curation="ok" onmouseover="steal()" style="x">block</div>'
                ),
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        stored = response.data["note"]
        # The allowed attributes survive...
        self.assertIn('href="/past-projects/project/x"', stored)
        self.assertIn('data-past-project-note-curation="ok"', stored)
        # ...but every event handler / style / unlisted attribute on those allowed tags is gone.
        self.assertNotIn("onclick", stored)
        self.assertNotIn("onmouseover", stored)
        self.assertNotIn("style", stored)
        self.assertNotIn("target", stored)
