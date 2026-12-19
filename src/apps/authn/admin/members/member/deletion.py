"""Deleting a whole member takes their own contacts and sign-in records with them.

Django's delete page (``get_deleted_objects``) asks the registered admin of every cascaded row for delete permission.
The Contact Emails admin refuses an owned primary (a member's sign-in address is never deleted on its own), and the
login-link, SMS-link, ticket-SMS, and MCP connection admins refuse deletes, so nearly every member showed
"lacking permissions" and both the delete page and "Delete selected members" answered 403. When the member goes, these
rows go with them:

- a contact email or phone owned by one of the members being deleted needs only the model's delete permission, not
  the per-row refusal;
- a sign-in record (``SIGN_IN_RECORD_MODELS``) reached by the cascade needs nothing more than deleting the member:
  it exists only for that member (or their event registration) and can never be deleted on its own.

Every other cascaded row is checked as Django does. On purpose that keeps an Admin's audit trail: their admin change
history (``admin.LogEntry``) and assistant action requests refuse the delete, so such an Admin is deactivated instead.
A row deleted on its own page is checked as before, and the lockout rules stay in ``lockout``.
"""

from django.contrib.admin.utils import get_deleted_objects

from ....models import ContactEmail, ContactPhone

OWN_CONTACT_MODELS = (ContactEmail, ContactPhone)
# By label, so authn imports no other business app.
SIGN_IN_RECORD_MODELS = frozenset(
    {
        "mail.LoginLinkToken",
        "mail.SmsLinkToken",
        "mail.TicketSms",
        # An AI client's grant to act as this member and its secrets. The call log keeps its rows (the connection
        # and actor are set to null), so the MCP audit trail outlives the member.
        "mcp_server.McpConnection",
        "mcp_server.McpAuthorizationCode",
        "mcp_server.McpAccessToken",
        "mcp_server.McpRefreshToken",
        "mcp_server.McpConfirmation",
    }
)


class _CascadedAdmin:
    """A registered admin seen from the member delete page."""

    def __init__(self, model_admin, member_ids):
        self._model_admin = model_admin
        self._member_ids = member_ids

    def __getattr__(self, name):
        return getattr(self._model_admin, name)


class _OwnContactsAdmin(_CascadedAdmin):
    """The deleted members' own contact rows need the model permission, not the per-row refusal."""

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.member_id in self._member_ids:
            return self._model_admin.has_delete_permission(request)
        return self._model_admin.has_delete_permission(request, obj)


class _SignInRecordsAdmin(_CascadedAdmin):
    """A sign-in record reached by the cascade goes with its member."""

    def has_delete_permission(self, request, obj=None):
        return True


class _MemberDeletionSite:
    """The admin site as ``get_deleted_objects`` reads it, with the contact and sign-in record admins wrapped."""

    def __init__(self, admin_site, member_ids):
        self._admin_site = admin_site
        self._member_ids = member_ids

    def get_model_admin(self, model):
        model_admin = self._admin_site.get_model_admin(model)
        if model in OWN_CONTACT_MODELS:
            return _OwnContactsAdmin(model_admin, self._member_ids)
        if model._meta.label in SIGN_IN_RECORD_MODELS:
            return _SignInRecordsAdmin(model_admin, self._member_ids)
        return model_admin

    def __getattr__(self, name):
        return getattr(self._admin_site, name)


class MemberDeletionMixin:
    """``MemberAdmin``: the delete page and "Delete selected members" let the members' own rows cascade."""

    def get_deleted_objects(self, objs, request):
        member_ids = {member.pk for member in objs}
        return get_deleted_objects(objs, request, _MemberDeletionSite(self.admin_site, member_ids))
