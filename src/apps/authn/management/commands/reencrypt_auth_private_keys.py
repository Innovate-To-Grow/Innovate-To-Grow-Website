"""Rewrite the stored password-transport private keys in one at-rest format (AES-256-GCM by default)."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.authn.services.security.rsa.key_reencryption import reencrypt_private_keys


class Command(BaseCommand):
    help = (
        "Re-encrypt stored RSA / hybrid password-transport private keys at rest. "
        "Default target is settings.AUTH_KEY_AT_REST_ALGORITHM; use --to fernet before rolling back to a release "
        "that only reads Fernet. Prints row counts only, never key material."
    )

    def add_arguments(self, parser):
        parser.add_argument("--to", choices=settings.AUTH_KEY_AT_REST_ALGORITHM_CHOICES, default=None)
        parser.add_argument("--dry-run", action="store_true", help="Count the rows that would change; write nothing.")

    def handle(self, *args, **options):
        target = options["to"] or settings.AUTH_KEY_AT_REST_ALGORITHM
        try:
            result = reencrypt_private_keys(target, dry_run=options["dry_run"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        verb = "would rewrite" if options["dry_run"] else "rewrote"
        for label in result.rewritten:
            self.stdout.write(
                f"{label}: {verb} {result.rewritten[label]}, already {target} or empty {result.unchanged[label]}"
            )
        self.stdout.write(self.style.SUCCESS(f"Target format: {target}; total {verb}: {result.total_rewritten}"))
