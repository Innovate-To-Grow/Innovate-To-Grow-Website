"""Account services: deletion, recovery channel selection, SMS password bridge, step-up and verified profile edits."""

from .channel_select import RecoveryChannel, mask_email, mask_phone, select_recovery_channel
from .delete_account import delete_member_account
from .recovery import (
    LastRecoveryContactError,
    NoRecoveryChannelError,
    count_verified_recovery_contacts,
)
from .session_revocation import revoke_member_sessions, revoke_step_up_grants
from .sms_password import request_sms_password_code, verify_sms_password_code_and_mint
from .step_up import (
    StepUpContactError,
    StepUpRequired,
    StepUpTarget,
    check_step_up_grant,
    request_step_up_code,
    resolve_step_up_target,
    trusted_step_up_targets,
    verify_step_up_code,
)
from .verified_email import member_verified_email
from .verified_profile import ProfileConflict, ProfileUpdateInvalid, apply_verified_profile_update

__all__ = [
    "delete_member_account",
    "revoke_member_sessions",
    "member_verified_email",
    # Recovery channel selection
    "RecoveryChannel",
    "select_recovery_channel",
    "mask_email",
    "mask_phone",
    # Recovery contacts
    "count_verified_recovery_contacts",
    "LastRecoveryContactError",
    "NoRecoveryChannelError",
    # SMS password bridge
    "request_sms_password_code",
    "verify_sms_password_code_and_mint",
    # Account step-up and verified profile edits
    "ProfileConflict",
    "ProfileUpdateInvalid",
    "StepUpContactError",
    "StepUpRequired",
    "StepUpTarget",
    "apply_verified_profile_update",
    "check_step_up_grant",
    "request_step_up_code",
    "resolve_step_up_target",
    "revoke_step_up_grants",
    "trusted_step_up_targets",
    "verify_step_up_code",
]
