from unittest.mock import patch

from django.contrib import admin
from django.contrib.admin.models import CHANGE, LogEntry

from apps.authn.models import Member
from apps.dynamic_forms.tests.admin.support.factories import respond
from apps.dynamic_forms.tests.helpers import make_published_form
from apps.mail.models import LoginLinkToken
from apps.mcp_server.services.operations.inventory.registry import sample_request
from apps.mcp_server.services.tools.admin.records.admin_filters import apply_filters
from apps.mcp_server.tests.helpers import make_admin

from ..workflows import DESCRIBE, PREVIEW, WorkflowTests, args


class SidebarFilterTests(WorkflowTests):
    def test_badge_values_are_filterable_and_declared_in_metadata(self):
        from datetime import timedelta

        from django.utils import timezone

        from apps.authn.models import AdminInvitation
        from apps.mail.models import EmailCampaign, SmsCampaign

        for model, kwargs, status in [
            (AdminInvitation, {"token": "private-token", "expires_at": timezone.now() + timedelta(hours=1)}, "pending"),
            (EmailCampaign, {"subject": "Event", "body": "Info"}, "draft"),
            (SmsCampaign, {"message": "Thanks"}, "draft"),
        ]:
            with self.subTest(model=model):
                obj = model.objects.create(**kwargs)
                target = {"model": model._meta.label}
                data = self.ok("describe_model", target)
                self.assertIn("status", {f["field"] for f in data["list_filter"]})
                rows = self.ok("search_records", {**target, "filters": {"status": status}, "fields": ["status"]})
                self.assertEqual(rows["results"][0]["pk"], str(obj.pk))
                self.assertEqual(rows["results"][0]["status"], status)
                self.assertNotIn("private-token", str(rows))

    def test_related_event_filter_matches_changelist_and_checks_access(self):
        from apps.event.models import CheckIn, CheckInRecord, Event
        from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket

        from ..paired.browser import url

        member = make_member()
        for i in range(2):
            event = make_event(name=f"Expo {i}", slug=f"expo-{i}")
            check = CheckIn.objects.create(event=event, name="Door")
            reg = make_registration(member, event, make_ticket(event))
            row = CheckInRecord.objects.create(check_in=check, registration=reg, scanned_by=self.admin)
        self.client.force_login(self.admin)
        result = self.client.get(url(CheckInRecord, "changelist"), {"check_in__event__id__exact": str(event.pk)})
        expected = [str(item.pk) for item in result.context_data["cl"].result_list]
        self.assertEqual(expected, [str(row.pk)])
        target = {"model": "event.CheckInRecord", "admin_filters": {"check_in__event": str(event.pk)}}
        data = self.ok("search_records", target)
        self.assertEqual([r["pk"] for r in data["results"]], expected)
        with patch.object(admin.site._registry[Event], "has_view_or_change_permission", return_value=False):
            self.assertIn("available", self.fails("search_records", target))

    def test_results_match_admin_and_unknown_choices_are_rejected(self):
        model = {"model": "authn.Member"}
        description = self.ok("describe_model", model)
        filters = {f["parameter"]: f["choices"] for f in description["admin_filters"]}
        self.assertIn("active", {c["value"] for c in filters["account"]})
        self.assertEqual({c["value"] for c in filters["account_type"]}, {"admin", "member"})
        for option, admin_flag in (("admin", True), ("member", False)):
            result = self.ok("search_records", {**model, "admin_filters": {"account_type": option}})
            self.assertEqual(result["count"], Member.objects.filter(is_staff=admin_flag).count())
        result = self.ok("search_records", {**model, "admin_filters": {"account": "active"}})
        self.assertEqual(result["count"], Member.objects.filter(is_active=True).count())
        for values in [{"account": "made-up"}, {"account": True}, {"account_type": "unknown"}, {"password": "new"}]:
            self.assertIn("filter", self.fails("search_records", {**model, "admin_filters": values}))
        ma = admin.site._registry[Member]
        cls = next(f for f in ma.get_list_filter(sample_request()) if getattr(f, "parameter_name", None) == "account")
        with patch.object(cls, "queryset", return_value=None):
            qs = ma.get_queryset(sample_request())
            self.assertIs(apply_filters(ma, sample_request(), qs, {"account": "active"}), qs)

    def test_protected_sidebar_filters_work_with_allowed_projection(self):
        form, version = make_published_form(owner=self.admin)
        respond(form, version)
        operation = "dynamic_forms.DynamicFormResponse.records"
        meta = self.ok(DESCRIBE, {"operation": operation})
        options = next(f["choices"] for f in meta["admin_filters"] if f["parameter"] == "attachments")
        counts = [len(self.inspect(operation, admin_filters={"attachments": c["value"]})["records"]) for c in options]
        self.assertEqual(set(counts), {0, 1})
        self.assertNotIn("answers", meta["columns"])
        self.assertIn(
            "not allowed",
            self.fails(
                "preview_admin_operation", {"operation": operation, "parameters": {"filters": {"answers": "secret"}}}
            ),
        )

    def test_protected_search_applies_form_grants_and_admin_number_lookup(self):
        other, version = make_published_form(owner=make_admin("other-admin@example.org"))
        hidden = respond(other, version)
        own, version = make_published_form(owner=self.admin)
        visible = respond(own, version)
        name = "dynamic_forms.DynamicFormResponse.records"
        result = self.inspect(
            name, query=f"#{visible.number}", filters={"number__gte": visible.number}, ordering=["-number"]
        )
        self.assertEqual([r["pk"] for r in result["records"]], [str(visible.pk)])
        self.assertNotIn(str(hidden.pk), str(result))
        self.assertIn("Cannot order", self.fails(PREVIEW, args(name, ordering=["answers"])))

    def test_admin_log_search_matches_object_labels_and_excludes_raw_change_messages(self):
        record = LogEntry.objects.create(
            user=self.admin,
            object_repr="Fixture object label",
            change_message="Fixture private detail",
            action_flag=CHANGE,
        )
        name = "admin.LogEntry.records"
        self.assertEqual(self.ok(DESCRIBE, {"operation": name})["search_fields"], ["object_repr"])
        result = self.inspect(name, query="object label")
        self.assertEqual([str(item["pk"]) for item in result["records"]], [str(record.pk)])
        self.assertNotIn(record.object_repr, str(result))
        self.assertEqual(self.inspect(name, query="private detail")["records"], [])

    def test_token_search_is_limited_to_related_member_address(self):
        name = "mail.LoginLinkToken.records"
        meta = self.ok(DESCRIBE, {"operation": name})
        self.assertEqual(meta["search_fields"], ["member__contact_emails__email_address"])
        ma = admin.site._registry[LoginLinkToken]
        with patch.object(type(ma), "get_search_results", return_value=(LoginLinkToken.objects.none(), True)):
            self.assertEqual(self.inspect(name, query="example.org")["records"], [])
        self.assertIn("not allowed", self.fails(PREVIEW, args(name, filters={"token__startswith": "ABC"})))
