"""Public reasons for refusing a one-address campaign retry."""

from enum import StrEnum


class RetryReason(StrEnum):
    UNAVAILABLE = "This retry is unavailable. Review the address and sending method again."
    RETRY_COPY = "A one-address retry draft cannot be duplicated into an ordinary campaign."
    INELIGIBLE_ADDRESS = "That address is not eligible for a retry draft."
    NO_ACTIVE_SENDER = "Email delivery must have an active sending method before a retry draft is created."
    REVIEW_REQUIRED = "Reload the retry page to review its sending method before creating the draft."
    INVALID_SNAPSHOT = "The reviewed sending-method snapshot is invalid; reload the retry page."
    CHANGED_SENDER = "The email sending method changed; reload the retry page and review it again."
    MISSING_SNAPSHOT = "The retry has no sending-method snapshot."
    UNKNOWN_PROVIDER = "The original sending provider cannot be verified for this sender-side rejection."
    SAME_PROVIDER = "This sender-side rejection requires a different configured sending provider."
    AUDIENCE_CHANGED = "The retry audience no longer matches its locked address."
    MEMBER_SELECTION = "A retry cannot contain selected or excluded members."
    CONTACT_INELIGIBLE = "The retry address is no longer eligible."
    PREVIOUS_DELIVERY = "A retry with prior delivery records cannot be queued again."
    LOG_COUNT = "A retry must have exactly one recipient log."
    LOG_ADDRESS = "The retry recipient no longer matches its locked address."
    LOG_CONTACT = "The retry recipient is no longer linked to the eligible contact."
    ALREADY_RETRIED = "This source campaign/address has already been retried successfully."
    RECIPIENT_COUNT = "A retry must resolve to exactly one recipient."
    RECIPIENT_ADDRESS = "The resolved retry recipient does not match its locked address."
    RECIPIENT_CONTACT = "The resolved retry recipient is no longer the eligible linked contact."


class RetryRefused(ValueError):
    """Keep provider diagnostics and chained exceptions out of Admin and MCP responses."""

    def __init__(self, reason: RetryReason) -> None:
        self.reason = reason if isinstance(reason, RetryReason) else RetryReason.UNAVAILABLE
        super().__init__(self.reason)

    def __str__(self) -> str:
        # Generic validation handlers also render this as a ValueError.
        return self.reason.value
