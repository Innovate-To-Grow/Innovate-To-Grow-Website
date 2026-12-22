from django.test import SimpleTestCase

from apps.dynamic_forms.services.answers import option_labels, snapshot_answer
from apps.dynamic_forms.services.schema import normalize_answer
from apps.dynamic_forms.tests.schema.support.factories import normalized, options

UPLOAD = "6f1c2a2e-1111-4a4a-8888-000000000001"


class SnapshotAnswerTests(SimpleTestCase):
    def test_text_entry(self):
        item = normalized("short_text", item_id="q_x", label="Project title")
        self.assertEqual(
            snapshot_answer(item, "Solar car"),
            {
                "id": "q_x",
                "type": "short_text",
                "label": "Project title",
                "source": "user_input",
                "value": "Solar car",
                "display": "Solar car",
            },
        )

    def test_unanswered_entry(self):
        entry = snapshot_answer(normalized("short_text"), None)
        self.assertEqual((entry["value"], entry["display"]), (None, ""))

    def test_normalized_answer_is_unwrapped_and_copied(self):
        item = normalized("full_name", item_id="q_n")
        answer = normalize_answer(item, {"first": "Ada", "last": "Lovelace"})
        entry = snapshot_answer(item, answer, source="member_profile")
        self.assertEqual(entry["value"], {"first": "Ada", "middle": "", "last": "Lovelace"})
        self.assertEqual((entry["display"], entry["source"]), ("Ada Lovelace", "member_profile"))
        answer.value["first"] = "Changed"
        self.assertEqual(entry["value"]["first"], "Ada")

    def test_choice_entries_keep_labels_at_submission(self):
        item = normalized("checkboxes", item_id="q_c", config={"options": options("Option A", "Option B")})
        entry = snapshot_answer(item, ["opt_0", "opt_1"])
        self.assertEqual((entry["labels"], entry["display"]), (["Option A", "Option B"], "Option A, Option B"))
        single = normalized("dropdown", config={"options": options("Only")})
        self.assertEqual(snapshot_answer(single, "opt_0")["labels"], ["Only"])
        self.assertEqual(snapshot_answer(single, None)["labels"], [])
        self.assertEqual(option_labels(single, "missing"), ["missing"])

    def test_contact_entries_record_verification(self):
        item = normalized("email", item_id="q_e")
        entry = snapshot_answer(item, "a@b.edu", verified=True, verification="account_contact", source="member_profile")
        self.assertEqual(
            entry,
            {
                "id": "q_e",
                "type": "email",
                "label": "Question",
                "source": "member_profile",
                "value": "a@b.edu",
                "verified": True,
                "verification": "account_contact",
                "display": "a@b.edu",
            },
        )
        plain = snapshot_answer(normalized("phone"), "2095550100")
        self.assertEqual(
            (plain["verified"], plain["verification"], plain["display"]), (False, "none", "(209) 555-0100")
        )
        blank = snapshot_answer(item, None, verified=True, verification="form_code")
        self.assertEqual((blank["verified"], blank["verification"]), (False, "none"))
        unverified = snapshot_answer(item, "a@b.edu", verified=False, verification="form_code")
        self.assertEqual(unverified["verification"], "none")

    def test_verification_extras_are_checked(self):
        item = normalized("email")
        with self.assertRaises(ValueError):
            snapshot_answer(item, "a@b.edu", verified=True)
        with self.assertRaises(ValueError):
            snapshot_answer(item, "a@b.edu", verified=True, verification="sms")

    def test_unknown_extras_are_refused(self):
        with self.assertRaises(TypeError):
            snapshot_answer(normalized("email"), "a@b.edu", challenge_id="abc")
        with self.assertRaises(TypeError):
            snapshot_answer(normalized("email"), "a@b.edu", verification_token="t", contact_id="c")

    def test_file_entries_keep_only_whitelisted_metadata(self):
        item = normalized("file_upload", item_id="q_f")
        files = [
            {
                "upload_id": UPLOAD,
                "name": "Proposal.pdf",
                "size": 1234,
                "content_type": "application/pdf",
                "path": "/x",
            },
            {"upload_id": UPLOAD, "name": "Notes.txt", "size": None},
            "junk",
        ]
        entry = snapshot_answer(item, [UPLOAD], files=files)
        self.assertEqual(
            entry["files"],
            [
                {"upload_id": UPLOAD, "name": "Proposal.pdf", "size": 1234, "content_type": "application/pdf"},
                {"upload_id": UPLOAD, "name": "Notes.txt", "size": 0, "content_type": ""},
            ],
        )
        self.assertEqual(entry["display"], "Proposal.pdf, Notes.txt")
        self.assertEqual(snapshot_answer(item, None, files=files)["files"], [])
