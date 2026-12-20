"""Apply the dynamic forms retention rules now (the background worker also runs them every hour).

manage.py dynamic_forms_cleanup            # delete what is due and print the counts
manage.py dynamic_forms_cleanup --dry-run  # print what would be deleted, change nothing

Only counts are printed: never form names, respondents, file names or storage keys.
"""

from django.core.management.base import BaseCommand

from apps.dynamic_forms.services.exports.upkeep import run_cleanup, summary_lines


class Command(BaseCommand):
    help = (
        "Purge expired temporary and rejected uploads, expire and delete old exports, delete stale response drafts "
        "and audit events older than two years. Submitted responses and their files are never deleted."
    )

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count what is due without changing anything.")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        result = run_cleanup(dry_run=dry_run)
        self.stdout.write("Dynamic forms cleanup (dry run, nothing changed):" if dry_run else "Dynamic forms cleanup:")
        for line in summary_lines(result):
            self.stdout.write(f"  {line}")
