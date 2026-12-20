"""The column plan and rows built from stored versions and snapshots (never from the current schema)."""

from apps.dynamic_forms.services.exports.columns.fixed import FIXED_HEADERS, local_timestamp, respondent
from apps.dynamic_forms.services.exports.columns.plan import plan_columns
from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, respond
from apps.dynamic_forms.tests.helpers import choice_options, question


class PlanColumnsTests(ExportTestCase):
    def test_full_history_rename_reorder_remove_type_change(self):
        v1 = publish_items(
            self.form,
            [
                question("q_name", "full_name", "Name"),
                question("q_email", "email", "Email"),
                question("q_size", "short_text", "Team size"),
                question("q_old", "short_text", "Dropped question"),
            ],
        )
        first = respond(
            self.form,
            v1,
            {
                "q_name": {"first": "Ada", "middle": "", "last": "Lovelace"},
                "q_email": "ada@example.com",
                "q_size": "four",
                "q_old": "kept",
            },
            extras={"q_email": {"verified": True, "verification": "form_code"}},
        )
        v2 = publish_items(
            self.form,
            [
                question("q_size", "number", "Team size"),
                question("q_name", "full_name", "Applicant name"),
                question("q_email", "email", "Contact email"),
                question("q_track", "checkboxes", "Tracks", config={"options": choice_options("AI", "Energy")}),
            ],
        )
        second = respond(self.form, v2, {"q_size": 4, "q_track": ["opt_a", "opt_b"]})

        plan = plan_columns(self.form, {v1.pk, v2.pk})

        answer_headers = plan.headers[len(FIXED_HEADERS) :]
        self.assertEqual(
            answer_headers,
            [
                "Team size",
                "Team size (as Short answer)",
                "Applicant name — First",
                "Applicant name — Middle",
                "Applicant name — Last",
                "Contact email",
                "Contact email — verified",
                "Tracks",
                "Dropped question (retired)",
            ],
        )
        self.assertEqual(
            plan.row(first, 1)[len(FIXED_HEADERS) :],
            ["", "four", "Ada", "", "Lovelace", "ada@example.com", "Yes", "", "kept"],
        )
        self.assertEqual(plan.row(second, 2)[len(FIXED_HEADERS) :], [4, "", "", "", "", "", "", "AI; Energy", ""])
        self.assertEqual(len(plan.widths), len(plan.headers))

    def test_the_fixed_columns(self):
        version = publish_items(self.form, [question("q_title", "short_text", "Project title")])
        guest = respond(
            self.form,
            version,
            {"q_title": "Solar"},
            label="John Smith",
            source_kind="page",
            source_route="/apply",
            source_title="Apply now",
            reviewed=True,
        )
        member = respond(self.form, version, {}, member=self.owner, label="Olive Owner")

        plan = plan_columns(self.form, {version.pk})

        self.assertEqual(plan.headers[:9], list(FIXED_HEADERS))
        self.assertIn("Submitted at (America/Los_Angeles)", plan.headers)
        row = plan.row(guest, version.number)
        self.assertEqual(
            row[:9],
            [
                str(guest.pk),
                guest.number,
                local_timestamp(guest.submitted_at),
                1,
                "CMS page",
                "Apply now",
                "/apply",
                "Guest",
                "Yes",
            ],
        )
        self.assertRegex(row[2], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d-0[78]:00$")
        self.assertEqual(plan.row(member, 1)[7:9], ["Olive Owner", "No"])
        self.assertEqual(
            respondent(type("R", (), {"member_ref": member.pk, "member_id": None, "respondent_label": ""})()), "Member"
        )
        self.assertEqual(local_timestamp(None), "")

    def test_a_question_named_like_a_fixed_column_is_told_apart(self):
        version = publish_items(
            self.form,
            [question("q_number", "number", "Number"), question("q_reviewed", "yes_no", "reviewed")],
        )

        plan = plan_columns(self.form, {version.pk})

        self.assertEqual(plan.headers[len(FIXED_HEADERS) :], ["Number [q_number]", "reviewed [q_reviewed]"])
        self.assertEqual(len(set(map(str.casefold, plan.headers))), len(plan.headers))

    def test_values_come_from_the_snapshot_not_the_current_schema(self):
        items = [question("q_track", "single_choice", "Track", config={"options": choice_options("Old label", "B")})]
        version = publish_items(self.form, items)
        response = respond(self.form, version, {"q_track": "opt_a"})
        renamed = [question("q_track", "single_choice", "Track", config={"options": choice_options("New label", "B")})]
        self.form.draft_schema = {"items": renamed}
        self.form.save(update_fields=["draft_schema"])

        plan = plan_columns(self.form, {version.pk})

        self.assertEqual(plan.row(response, 1)[-1], "Old label")
