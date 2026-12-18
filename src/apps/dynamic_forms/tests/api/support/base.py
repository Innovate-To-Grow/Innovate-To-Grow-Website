"""``FormApiTestCase``: a published form, an API client and helpers for the endpoints under ``/dynamic-forms/``."""

import uuid
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.dynamic_forms.tests.helpers import make_published_form, question, use_in_memory_storage

from .files import upload_file

SEND_EMAIL = "apps.authn.services.email.send_email.send_verification_email"
RANDOM_CODE = "apps.authn.services.email.challenges._random_code"
EMAIL_CODE = "246810"


def email_question(item_id="q_email", *, required=False, verify=True, accept_account=True, **overrides) -> dict:
    verification = {"mode": "required" if verify else "none", "accept_account_verified": accept_account}
    return question(item_id, "email", "Email", required=required, verification=verification, **overrides)


def phone_question(item_id="q_phone", *, required=False, verify=True, accept_account=True, **overrides) -> dict:
    verification = {"mode": "required" if verify else "none", "accept_account_verified": accept_account}
    return question(item_id, "phone", "Phone", required=required, verification=verification, **overrides)


def account_question(item_id, type_, label, *, profile_field=None, **overrides) -> dict:
    """An account-linked (``member_profile``) question; ``profile_field`` defaults to the type."""
    account = {"profile_field": profile_field or type_, "allow_inline_edit": True}
    return question(item_id, type_, label, source="member_profile", account=account, **overrides)


class FormApiTestCase(TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.storage = use_in_memory_storage(self)
        self.client = APIClient()

    # -- forms ---------------------------------------------------------------------------------------------------
    def publish(self, items=None, *, settings=None, **fields):
        return make_published_form(items=items, settings=settings, **fields)

    def url(self, form, suffix: str = "") -> str:
        return f"/dynamic-forms/{form.slug}/{suffix}"

    # -- submissions ---------------------------------------------------------------------------------------------
    def payload(self, version, answers, *, source=None, key=None) -> dict:
        return {
            "version_id": str(version.pk),
            "submission_key": str(key or uuid.uuid4()),
            "source": {"kind": "standalone"} if source is None else source,
            "answers": answers,
        }

    def submit(self, form, version, answers, *, client=None, **kwargs):
        body = self.payload(version, answers, **kwargs)
        return (client or self.client).post(self.url(form, "responses/"), body, format="json")

    # -- verification --------------------------------------------------------------------------------------------
    def send_code(self, form, version, field_id, destination, *, client=None):
        body = {"version_id": str(version.pk), "field_id": field_id, "destination": destination}
        with patch(SEND_EMAIL) as sender, patch(RANDOM_CODE, return_value=EMAIL_CODE):
            response = (client or self.client).post(self.url(form, "verification/send/"), body, format="json")
        self.sent_email = sender
        return response

    def check_code(self, form, version, field_id, destination, challenge_id, *, code=EMAIL_CODE, client=None):
        body = {
            "version_id": str(version.pk),
            "field_id": field_id,
            "destination": destination,
            "challenge_id": challenge_id,
            "code": code,
        }
        return (client or self.client).post(self.url(form, "verification/verify/"), body, format="json")

    def verified_answer(self, form, version, field_id, destination, *, client=None, code=EMAIL_CODE) -> dict:
        """Send + verify a code for ``destination``; the answer object carrying the proof."""
        sent = self.send_code(form, version, field_id, destination, client=client)
        self.assertEqual(sent.status_code, 200, sent.data)
        checked = self.check_code(
            form, version, field_id, destination, sent.data["challenge_id"], client=client, code=code
        )
        self.assertEqual(checked.status_code, 200, checked.data)
        answer = {"value": destination, "challenge_id": checked.data["challenge_id"]}
        if "verification_token" in checked.data:
            answer["verification_token"] = checked.data["verification_token"]
        return answer

    # -- uploads -------------------------------------------------------------------------------------------------
    def upload(self, form, version, field_id="q_file", file=None, *, client=None):
        body = {"version_id": str(version.pk), "field_id": field_id, "file": file or upload_file()}
        return (client or self.client).post(self.url(form, "uploads/"), body, format="multipart")
