"""s15-05: the sync timing radios keep their own accessible names."""

from django.test import TestCase

from apps.event.admin.registration_sheet.form import RegistrationSheetSyncForm
from apps.event.models import RegistrationSheetSyncConfig
from apps.event.tests.helpers import make_event


class SyncModeRadioLabelTests(TestCase):
    def test_radio_options_have_no_group_aria_label(self):
        event = make_event()
        form = RegistrationSheetSyncForm(event=event, config=RegistrationSheetSyncConfig(event=event))

        html = str(form["sync_mode"])

        self.assertIn('type="radio"', html)
        self.assertNotIn("aria-label", html)
        self.assertIn("aria-label", str(form["header_row"]))
