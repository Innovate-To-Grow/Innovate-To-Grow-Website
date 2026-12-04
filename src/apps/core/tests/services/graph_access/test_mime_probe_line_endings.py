"""The access check's MIME probe is sent with CRLF line endings, as the site sends its own mail.

It used ``as_bytes()``, whose bare-LF quoted-printable soft line break (``=\\n``) Exchange Online mis-decodes: the
probe email arrived reading "No action is needed=this message can be deleted.", and the probe did not exercise the
MIME the site really sends.
"""

import base64
import email
import email.policy

from django.core.cache import cache
from django.test import TestCase

from apps.core.services.email.graph.access_check.probes import PROBE_BODY, Prober
from apps.core.tests.services.delivery_rates.email.test_graph_rate_control import GraphTrafficMixin
from apps.core.tests.services.delivery_rates.helpers import FakeClock
from apps.core.tests.services.graph.provider.test_email_graph import MAILBOX


class MimeProbeLineEndingTests(GraphTrafficMixin, TestCase):
    def setUp(self):
        cache.clear()
        super().setUp()
        FakeClock().install(self)

    def test_the_probe_email_is_crlf_mime_that_decodes_to_the_probe_text(self):
        Prober("token", timeout=5).send_mime(MAILBOX)

        raw = base64.b64decode(self.fake.requests[-1].body)
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))  # no bare LF, so no "=LF" soft line break
        parsed = email.message_from_bytes(raw, policy=email.policy.default)
        self.assertEqual(parsed.get_content().strip(), PROBE_BODY.strip())
