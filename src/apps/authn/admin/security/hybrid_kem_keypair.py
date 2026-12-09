"""Admin for the hybrid post-quantum password-transport key pairs: read-only, the private key never shown."""

from django.contrib import admin

from apps.core.admin import BaseModelAdmin

from ...models import HybridKEMKeypair


@admin.register(HybridKEMKeypair)
class HybridKEMKeypairAdmin(BaseModelAdmin):
    """Keys are generated and rotated by the auth service; staff can only inspect, rotate or retire them."""

    list_display = ("name", "key_id", "algorithm", "is_active", "created_at", "rotated_at")
    list_filter = ("is_active", "created_at", "rotated_at")
    search_fields = ("name", "key_id")
    fields = ("name", "key_id", "algorithm", "is_active", "public_key", "created_at", "rotated_at")
    readonly_fields = fields
    actions = ["deactivate_keypairs", "rotate_keypairs"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        # The change page is the read-only detail view; nothing on it saves.
        return super().has_change_permission(request, obj) and request.method in ("GET", "HEAD")

    @admin.action(description="Deactivate selected keypairs")
    def deactivate_keypairs(self, request, queryset):
        updated = 0
        for keypair in queryset.filter(is_active=True):
            keypair.deactivate()
            updated += 1
        self.message_user(request, f"{updated} keypair(s) deactivated.")

    @admin.action(description="Rotate selected keypairs")
    def rotate_keypairs(self, request, queryset):
        rotated = 0
        for keypair in queryset.filter(is_active=True):
            keypair.rotate()
            rotated += 1
        self.message_user(request, f"{rotated} keypair(s) rotated.")
