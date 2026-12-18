"""The binding of a form proof: one form, one version, one question and one respondent (DESIGN 5.7).

authn stores ``context_identifier`` on the challenge and matches it at verify and consume time, so a code or token
issued for another form, version, question or respondent never satisfies this one.
"""

import hashlib

from apps.dynamic_forms.services.submissions.common.versions import (
    accepts_account_verified,
    is_member_profile,
    questions_by_id,
    requires_verification,
    version_items,
)

PURPOSE = "dynamic_form"
CONTEXT_PREFIX = "dynamic-form:"
CONTEXT_DIGEST_LENGTH = 48


def context_identifier(form, version, field_id: str, principal) -> str:
    """``"dynamic-form:" + sha256("<form>:<version>:<field>:<principal>")[:48]``."""
    raw = f"{form.pk}:{version.pk}:{field_id}:{principal.context_key}"
    return CONTEXT_PREFIX + hashlib.sha256(raw.encode()).hexdigest()[:CONTEXT_DIGEST_LENGTH]


def verifiable_item(version, field_id) -> dict | None:
    """A question taking a form code, including linked contacts that need a fresh proof."""
    item = questions_by_id(version_items(version)).get(field_id) if isinstance(field_id, str) else None
    if item is None or not requires_verification(item):
        return None
    if is_member_profile(item) and accepts_account_verified(item):
        return None
    return item
