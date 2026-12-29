"""Operations whose approved effects are applied through MCP replay."""

TICKET_REPLAY_OPERATIONS = frozenset({"tickets.send", "tickets.create_and_send", "tickets.save_and_send"})
REPLAYABLE_MEMBER_WRITES = frozenset(
    {
        "authn.ContactEmail.add",
        "authn.ContactEmail.change",
        "authn.ContactEmail.delete_selected",
        "authn.ContactEmail.list_edit",
        "authn.ContactEmail.make_primary",
        "authn.ContactEmail.mark_unverified",
        "authn.ContactEmail.mark_verified",
        "authn.ContactEmail.toggle_subscribe",
        "authn.ContactPhone.add",
        "authn.ContactPhone.change",
        "authn.ContactPhone.delete_selected",
        "authn.ContactPhone.list_edit",
        "authn.ContactPhone.mark_unverified",
        "member.access",
        "member.add_with_contacts",
        "member.contacts",
        "member.normalize_phones",
        "member.switch_primary",
        "members.apply",
    }
)


REPLAYABLE_SHEET_WRITES = frozenset(
    {
        "authn.MemberSheetSyncConfig.add",
        "authn.MemberSheetSyncConfig.change",
        "authn.MemberSheetSyncConfig.delete_selected",
        "projects.PastProjectsSheetConfig.add",
        "projects.PastProjectsSheetConfig.change",
        "past_projects.auto_sync",
    }
)


SEND_VERIFICATION_WRITES = frozenset(
    f"core.SendVerificationConfig.{action}" for action in ("add", "change", "delete", "delete_selected")
)
