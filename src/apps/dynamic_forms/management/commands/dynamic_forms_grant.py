"""Grant or revoke an Admin's capabilities on one dynamic form (operators with shell access).

manage.py dynamic_forms_grant --form project-proposal --member someone@ucmerced.edu
manage.py dynamic_forms_grant --form project-proposal --member someone@ucmerced.edu --capabilities view_responses,export_responses
manage.py dynamic_forms_grant --form project-proposal --member someone@ucmerced.edu --revoke
"""

from django.core.management.base import BaseCommand, CommandError

from apps.authn.models import ContactEmail
from apps.core.utils.access import user_is_admin
from apps.dynamic_forms.access import revoke_grant, set_grant
from apps.dynamic_forms.constants import CAPABILITIES
from apps.dynamic_forms.models import DynamicForm, DynamicFormGrant


def parse_capabilities(raw: str) -> list[str]:
    value = (raw or "").strip().lower()
    if value in ("", "all"):
        return list(CAPABILITIES)
    chosen = [part.strip() for part in value.split(",") if part.strip()]
    unknown = sorted(set(chosen) - set(CAPABILITIES))
    if unknown:
        raise CommandError(f"Unknown capabilities: {', '.join(unknown)}. Choose from: all, {', '.join(CAPABILITIES)}.")
    return [capability for capability in CAPABILITIES if capability in chosen]


class Command(BaseCommand):
    help = "Grant (or with --revoke remove) an Admin's capabilities on a dynamic form."

    def add_arguments(self, parser):
        parser.add_argument("--form", required=True, help="The form's slug.")
        parser.add_argument("--member", required=True, help="An email address of the member (any of their emails).")
        parser.add_argument(
            "--capabilities",
            default="all",
            help=f"'all' (default) or a comma-separated list of: {', '.join(CAPABILITIES)}.",
        )
        parser.add_argument("--revoke", action="store_true", help="Remove the capabilities instead of granting them.")

    def handle(self, *args, **options):
        form = DynamicForm.objects.filter(slug=(options["form"] or "").strip().lower()).first()
        if form is None:
            raise CommandError("No dynamic form has that slug.")
        member = self._member(options["member"])
        capabilities = parse_capabilities(options["capabilities"])
        if options["revoke"]:
            changed = revoke_grant(form, member, capabilities=capabilities)
            message = "Capabilities removed." if changed else "Nothing to remove."
        else:
            if not user_is_admin(member):
                raise CommandError("Only active Admins can hold form capabilities. Make the member an Admin first.")
            set_grant(form, member, capabilities)
            message = "Capabilities granted."
        remaining = DynamicFormGrant.objects.filter(form=form, member=member).values_list("capabilities", flat=True)
        current = remaining.first() or []
        self.stdout.write(
            self.style.SUCCESS(
                f"{message} Member {member.pk} now holds on '{form.slug}': {', '.join(current) or 'nothing'}."
            )
        )

    @staticmethod
    def _member(raw_email):
        email = (raw_email or "").strip().lower()
        contact = (
            ContactEmail.objects.filter(email_address__iexact=email, member__isnull=False)
            .select_related("member")
            .order_by("-verified", "created_at")
            .first()
        )
        if contact is None:
            raise CommandError("No member has that email address.")
        return contact.member
