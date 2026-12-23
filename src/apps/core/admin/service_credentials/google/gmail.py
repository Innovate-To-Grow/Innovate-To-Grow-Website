from django import forms
from django.contrib import admin, messages
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from unfold.decorators import action, display
from unfold.widgets import UnfoldAdminPasswordToggleWidget

from apps.core.admin.common.controls import activate_config
from apps.core.admin.mixins.post_only import post_only_action
from apps.core.models import GmailAccessAccount

from ...common.base import BaseModelAdmin


class GmailAccessAccountForm(forms.ModelForm):
    class Meta:
        model = GmailAccessAccount
        fields = "__all__"
        widgets = {
            "gmail_password": UnfoldAdminPasswordToggleWidget(attrs={}, render_value=True),
        }


@admin.register(GmailAccessAccount)
class GmailAccessAccountAdmin(BaseModelAdmin):
    form = GmailAccessAccountForm
    list_display = (
        "name",
        "status_badge",
        "imap_host",
        "gmail_username",
        "show_in_inbox",
        "reply_enabled",
        "updated_at",
    )
    list_filter = ("is_active", "show_in_inbox", "reply_enabled")
    search_fields = ("name", "gmail_username", "imap_host")
    ordering = ("-is_active", "-updated_at")
    actions_detail = ["activate_this_config"]

    fieldsets = (
        (
            None,
            {"fields": (("name", "is_active"),)},
        ),
        (
            _("Gmail IMAP"),
            {
                "fields": (
                    "imap_host",
                    ("gmail_username", "gmail_password"),
                ),
                "description": "Credentials used to read recent sent Gmail templates over IMAP.",
            },
        ),
        (
            _("Mail Inbox"),
            {
                "fields": (
                    ("show_in_inbox", "reply_enabled"),
                    ("smtp_host", "smtp_port"),
                ),
                "description": (
                    "The active account is always read in Mail -> Inbox; others are read when Show in Inbox is on. "
                    "Replies from this address go over SMTP (STARTTLS) with the login above."
                ),
            },
        ),
        (_("Info"), {"fields": ("updated_at",)}),
    )
    readonly_fields = ("updated_at",)

    @display(description="Status", label=True)
    def status_badge(self, obj):
        if obj.is_active:
            return "Active", "success"
        return "Inactive", "danger"

    @action(description="Activate this config", url_path="activate", icon="check_circle")
    @post_only_action(
        title="Activate this config",
        message="Make this the active Gmail access account? The currently active one is deactivated.",
        button="Activate",
    )
    def activate_this_config(self, request, object_id):
        obj = GmailAccessAccount.objects.get(pk=object_id)
        activate_config(obj)
        messages.success(request, f'"{obj.name}" is now the active Gmail access account.')
        return HttpResponseRedirect(reverse("admin:core_gmailaccessaccount_change", args=[object_id]))

    # noinspection PyUnusedLocal,PyMethodMayBeStatic
    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_active:
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions
