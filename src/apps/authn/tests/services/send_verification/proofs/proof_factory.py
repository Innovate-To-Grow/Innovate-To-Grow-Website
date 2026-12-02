"""Mint real ALTCHA proofs and policy objects for the proof-verification unit tests."""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta

from apps.authn.services.send_verification.rules.config import SendVerificationSettings
from apps.authn.services.send_verification.rules.constants import ALGORITHM_PBKDF2_SHA256

CURRENT_SECRET = "current-test-signing-secret"  # nosec B105 - test-only value
PREVIOUS_SECRET = "previous-test-signing-secret"  # nosec B105 - test-only value
COST = 10


def policy(**overrides) -> SendVerificationSettings:
    values = {
        "mode": "enforce",
        "hmac_secret": CURRENT_SECRET,
        "hmac_key_secret": "",
        "hmac_secret_previous": "",
        "hmac_key_secret_previous": "",
        "algorithm": ALGORITHM_PBKDF2_SHA256,
        "cost": COST,
        "ttl_seconds": 300,
        "max_payload_bytes": 8192,
        "destination_hourly_limit": 5,
        "destination_cooldown_seconds": 0,
        "sms_daily_limit": None,
        "idempotency_ttl_seconds": 600,
        "retention_days": 7,
    }
    values.update(overrides)
    return SendVerificationSettings(**values)


def solved_payload(*, secret=CURRENT_SECRET, expires_in=timedelta(minutes=5), data=None, cost=COST) -> str:
    from altcha import Payload, create_challenge, solve_challenge

    challenge = create_challenge(
        algorithm=ALGORITHM_PBKDF2_SHA256,
        cost=cost,
        expires_at=datetime.now(UTC) + expires_in,
        hmac_secret=secret,
        data=data if data is not None else {"challenge_id": str(uuid.uuid4()), "operation": "register"},
    )
    solution = solve_challenge(challenge)
    assert solution is not None, "test challenge must be solvable"
    return Payload(challenge, solution).to_base64()


def encode(document) -> str:
    return base64.b64encode(json.dumps(document).encode()).decode()


def edit_parameters(payload: str, **changes) -> str:
    document = json.loads(base64.b64decode(payload))
    document["challenge"]["parameters"].update(changes)
    return encode(document)
