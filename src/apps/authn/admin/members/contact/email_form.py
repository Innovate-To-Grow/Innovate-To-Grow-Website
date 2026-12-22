from django import forms
from django.utils.translation import gettext_lazy as _

from ....models import ContactEmail
from ..shared.help_texts import EMAIL_HELP_TEXTS, EMAIL_LABELS

PRIMARY_EMAIL_EDIT_ERROR = _(
    "The current primary email's owner, address, and type cannot be edited directly. "
    "Make another verified email primary first: “Switch primary email” on the member page, or the action "
    "“Make selected email primary” here."
)


PRIMARY_EMAIL_DELETE_ERROR = _(
    "The current primary email cannot be deleted directly. Make another email primary first."
)


PRIMARY_EMAIL_PROMOTION_ERROR = _(
    "A primary email cannot be assigned directly. Use the 'Make selected email primary' action, or “Switch primary "
    "email” on the member page."
)


PRIMARY_EMAIL_UNVERIFIED_ERROR = _(
    "A member's first primary email must be marked verified. An unverified primary email cannot be used to sign in. "
    "Tick Verified, or choose another type."
)


def _primary_identity_changed(current, candidate) -> bool:
    """Return whether an update would rewrite the identity/type of a primary row."""
    return (
        current.member_id != candidate.member_id
        or current.email_address != candidate.email_address
        or current.email_type != candidate.email_type
    )


class ContactEmailAdminForm(forms.ModelForm):
    """Reject forged form submissions that bypass primary-email admin controls."""

    class Meta:
        model = ContactEmail
        fields = "__all__"
        labels = EMAIL_LABELS
        help_texts = EMAIL_HELP_TEXTS

    def clean(self):
        cleaned_data = super().clean()
        current = ContactEmail.objects.filter(pk=self.instance.pk).first() if self.instance.pk else None
        adopted = current is None or current.member_id is None
        if (
            adopted
            and cleaned_data.get("member") is not None
            and cleaned_data.get("email_type") == "primary"
            and not cleaned_data.get("verified", False)
        ):
            # Same rule as the member page's inline: a row given an owner here would otherwise silently make that
            # member's primary an address nobody has proven (model clean() only refuses a second primary).
            raise forms.ValidationError(PRIMARY_EMAIL_UNVERIFIED_ERROR)
        if current is None:
            return cleaned_data
        if current.member_id is None:
            # An unowned row has no sign-in address to protect; let an admin adopt or fix it.
            return cleaned_data

        requested_member = cleaned_data.get("member", current.member)
        requested_email = cleaned_data.get("email_address", current.email_address)
        requested_type = cleaned_data.get("email_type", current.email_type)

        if current.email_type == "primary" and (
            requested_member != current.member
            or requested_email != current.email_address
            or requested_type != current.email_type
        ):
            raise forms.ValidationError(PRIMARY_EMAIL_EDIT_ERROR)

        if current.email_type != "primary" and requested_type == "primary":
            raise forms.ValidationError(PRIMARY_EMAIL_PROMOTION_ERROR)

        return cleaned_data
