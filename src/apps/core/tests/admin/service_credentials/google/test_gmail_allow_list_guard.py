"""The Gmail API config page cannot stop email that Gmail sends: the active config keeps the From address on its
allow-list, and cannot be deleted. Standbys, and configs email does not use, change freely."""

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.admin.service_credentials.gmail_api.config import WOULD_STOP_EMAIL
from apps.core.models import EmailServiceConfig, GmailApiSubject
from apps.core.tests.gmail_api_helpers import SUBJECT, make_config, make_email_config, reset_gmail_state
from apps.event.tests.helpers import make_superuser

OTHER = "other@g.ucmerced.edu"
STOPS = WOULD_STOP_EMAIL.format(from_email=SUBJECT)


def change_data(config, *, delete=(), rename=None, extra=()):
    subjects = list(config.subjects.order_by("subject"))
    data = {
        "name": config.name,
        "credential_mail": config.credential_mail,
        "max_recipients_per_message": config.max_recipients_per_message,
        "max_message_bytes": config.max_message_bytes,
        "subjects-TOTAL_FORMS": len(subjects) + len(extra),
        "subjects-INITIAL_FORMS": len(subjects),
    }
    if config.is_active:
        data["is_active"] = "on"
    for index, row in enumerate(subjects):
        data |= {
            f"subjects-{index}-id": row.pk,
            f"subjects-{index}-config": config.pk,
            f"subjects-{index}-subject": (rename or {}).get(row.subject, row.subject),
        }
        if row.subject in delete:
            data[f"subjects-{index}-DELETE"] = "on"
    for offset, subject in enumerate(extra, start=len(subjects)):
        data[f"subjects-{offset}-subject"] = subject
    return data


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class GmailAllowListGuardTests(TestCase):
    def setUp(self):
        cache.clear()
        reset_gmail_state()
        self.client.force_login(make_superuser())
        self.config = make_config(subjects=(SUBJECT, OTHER))
        self.email = make_email_config()

    def post(self, config, data):
        return self.client.post(reverse("admin:core_gmailapiproviderconfig_change", args=[config.pk]), data)

    def assert_refused(self, response, config, *subjects):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, STOPS.split(",")[0])
        self.assertEqual(set(config.subjects.values_list("subject", flat=True)), set(subjects))

    def test_removing_the_from_address_of_the_active_config_is_refused(self):
        response = self.post(self.config, change_data(self.config, delete=(SUBJECT,)))
        self.assert_refused(response, self.config, SUBJECT, OTHER)

    def test_renaming_the_from_address_away_is_refused(self):
        response = self.post(self.config, change_data(self.config, rename={SUBJECT: "renamed@g.ucmerced.edu"}))
        self.assert_refused(response, self.config, SUBJECT, OTHER)

    def test_other_accounts_can_be_removed_while_the_from_address_stays(self):
        response = self.post(self.config, change_data(self.config, delete=(OTHER,)))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(self.config.subjects.values_list("subject", flat=True)), [SUBJECT])

    def test_a_standby_config_may_drop_the_from_address(self):
        standby = make_config(active=False, subjects=(SUBJECT, OTHER), name="Standby")

        response = self.post(standby, change_data(standby, delete=(SUBJECT,)))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(standby.subjects.filter(subject=SUBJECT).exists())

    def test_with_email_on_another_provider_the_active_config_changes_freely(self):
        EmailServiceConfig.objects.filter(pk=self.email.pk).update(provider=EmailServiceConfig.Provider.SES)

        response = self.post(self.config, change_data(self.config, delete=(SUBJECT,)))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(GmailApiSubject.objects.filter(config=self.config, subject=SUBJECT).exists())

    def test_an_invalid_row_reports_its_own_error_first(self):
        response = self.post(self.config, change_data(self.config, delete=(SUBJECT,), extra=("not an address",)))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, STOPS.split(",")[0])
        self.assertTrue(self.config.subjects.filter(subject=SUBJECT).exists())

    def test_the_active_config_cannot_be_deleted_but_a_standby_can(self):
        standby = make_config(active=False, subjects=(OTHER,), name="Standby")
        delete = "admin:core_gmailapiproviderconfig_delete"

        self.assertEqual(self.client.get(reverse(delete, args=[self.config.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse(delete, args=[standby.pk])).status_code, 200)
        changelist = self.client.get(reverse("admin:core_gmailapiproviderconfig_changelist"))
        actions = [name for name, _label in changelist.context["action_form"].fields["action"].choices]
        self.assertNotIn("delete_selected", actions)
