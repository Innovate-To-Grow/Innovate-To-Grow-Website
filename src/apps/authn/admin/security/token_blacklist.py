"""
Read-only admin for the JWT refresh-token tables (SimpleJWT's ``token_blacklist`` app).

- Outstanding Tokens: every refresh token that was issued (tokens rotate, so each refresh adds one).
- Blacklisted Tokens: the refresh tokens that were revoked. A row here is what stops a revoked token from being
  accepted again, so deleting one revives the token until it expires. SimpleJWT's own page for it lets any Admin add,
  change and delete rows.

Both pages here list, search and show rows, and nothing else: no add, change, delete or bulk action. Only the token
flows write these tables: issuing and refreshing a token, signing out, and ending a member's sessions on a password
change (``apps.authn.services.account.session_revocation``).
"""

# ``apps.authn`` is listed before ``rest_framework_simplejwt.token_blacklist`` in INSTALLED_APPS, so Django imports this
# package first. Importing SimpleJWT's admin module here registers its two pages now (a module loads only once, so
# Django does not run it again later), which gives ``unregister`` below something to remove. Without the import it
# raises ``NotRegistered`` at startup.
import rest_framework_simplejwt.token_blacklist.admin  # noqa: F401
from django.contrib import admin
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.core.admin import ReadOnlyModelAdmin

admin.site.unregister([OutstandingToken, BlacklistedToken])


class _ReadOnlyTokenAdmin(ReadOnlyModelAdmin):
    """What both token pages share: view-only, and no bulk action at all."""

    def get_actions(self, request):
        # ``ReadOnlyModelAdmin`` drops ``delete_selected``; ``DataExportMixin`` would add "Export selected data" to
        # every admin, which neither of SimpleJWT's pages ever offered.
        actions = super().get_actions(request)
        actions.pop("export_data", None)
        return actions


@admin.register(OutstandingToken)
class OutstandingTokenAdmin(_ReadOnlyTokenAdmin):
    """Refresh tokens that were issued: who they were issued to, when, and when they expire."""

    list_display = ("jti", "user", "created_at", "expires_at")
    search_fields = ("user__id", "jti")
    ordering = ("user",)
    fields = readonly_fields = ("user", "jti", "token", "created_at", "expires_at")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("user")


@admin.register(BlacklistedToken)
class BlacklistedTokenAdmin(_ReadOnlyTokenAdmin):
    """Refresh tokens that were revoked, shown with the token they belong to."""

    list_display = ("token_jti", "token_user", "token_created_at", "token_expires_at", "blacklisted_at")
    search_fields = ("token__user__id", "token__jti")
    ordering = ("token__user",)
    fields = readonly_fields = ("token", "blacklisted_at")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("token__user")

    @admin.display(description="jti", ordering="token__jti")
    def token_jti(self, obj):
        return obj.token.jti

    @admin.display(description="user", ordering="token__user")
    def token_user(self, obj):
        return obj.token.user

    @admin.display(description="created at", ordering="token__created_at")
    def token_created_at(self, obj):
        return obj.token.created_at

    @admin.display(description="expires at", ordering="token__expires_at")
    def token_expires_at(self, obj):
        return obj.token.expires_at
