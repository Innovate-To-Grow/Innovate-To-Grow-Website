from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.apps import apps
from django.contrib.admin.models import DELETION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.db import transaction
from django.test import override_settings
from django.utils import timezone

from apps.authn.models import ContactEmail
from apps.cms.models import CMSPage
from apps.event.tests.helpers import make_member
from apps.helpdesk.services.tickets.numbering import create_ticket
from apps.mcp_server.services.operations.inventory.registry import inventory
from apps.mcp_server.tests.helpers import decide
from apps.projects.models import PastProjectShare, Project, Semester

from .. import make_project, make_semester
from ..paired import protected
from ..paired.browser import submit
from ..paired.cases import form_cases
from .browser import ActionCase, selection


class BulkDeleteTests(ActionCase):
    def extras(self):
        outstanding = apps.get_model("token_blacklist.OutstandingToken").objects.create(
            user=self.admin, jti="identifier", token="test-credential", expires_at=timezone.now()
        )
        return [
            apps.get_model("token_blacklist.BlacklistedToken").objects.create(token=outstanding),
            CMSPage.objects.create(title="Page", slug="page", route="/page"),
            PastProjectShare.objects.create(created_by=self.admin, name="Temporary"),
            create_ticket(subject="Question", requester_email="requester@example.com"),
            ContactEmail.objects.create(
                member=make_member("contacts@example.org"),
                email_type="secondary",
                email_address="secondary@example.org",
            ),
        ]

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def create(self, model, values):
        if model._meta.label == "authn.MemberSheetSyncConfig":
            model.objects.all().delete()
        existing = list(model._base_manager.values_list("pk", flat=True))
        response = submit(self.client, model, None, values)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", {}).get("errors"))
        return model._base_manager.exclude(pk__in=existing).get()

    @patch("botocore.client.BaseClient._make_api_call", side_effect=AssertionError("provider call"))
    def test_every_registered_delete_selected_with_history(self, provider):
        self.enterContext(override_settings(MEDIA_ROOT=self.enterContext(TemporaryDirectory())))
        targets = {row.model for row in inventory() if row.kind == "action" and row.name == "delete_selected"}
        seeds = {**form_cases(), **protected.cases()}
        extras = {obj._meta.label: obj for obj in self.extras()}
        for label in sorted(targets):
            with self.subTest(label=label), transaction.atomic():
                cache.clear()
                model = apps.get_model(label)
                obj = extras.get(label) or self.create(model, seeds[label][0])
                pk = obj.pk

                def read(model=model, pk=pk):
                    rows = model._base_manager.filter(pk=pk)
                    log = LogEntry.objects.filter(
                        action_flag=DELETION,
                        object_id=str(pk),
                        user=self.admin,
                        content_type=ContentType.objects.get_for_model(model, for_concrete_model=False),
                    )
                    return rows.exists(), log.count()

                self.compare("delete_selected", read, obj)
                self.assertEqual(read(), (False, 1))
                transaction.set_rollback(True)
        provider.assert_not_called()

    def test_multiple_selection_rechecks_dependency_added_after_signoff(self):
        one, two = make_semester(2024), make_semester(2025)
        make_project(one)
        make_project(two)
        call = selection("delete_selected", one, two)
        decision = self.ok(*call)
        decide(decision, self.admin)
        make_project(one, title="New entry")
        self.assertIn("changed", self.fails(*call))

        def read():
            return Semester.objects.count(), Project.objects.count()

        self.assertEqual(read(), (2, 3))
        self.compare("delete_selected", read, one, two)
        self.assertEqual(read(), (0, 0))

    def test_primary_contact_blocks_the_whole_selection(self):
        member = make_member()
        primary = member.contact_emails.get()
        other = ContactEmail.objects.create(member=member, email_type="secondary", email_address="other@example.com")
        self.assertIn("delete", self.fails(*selection("delete_selected", other, primary)))
        self.assertEqual(member.contact_emails.count(), 2)
