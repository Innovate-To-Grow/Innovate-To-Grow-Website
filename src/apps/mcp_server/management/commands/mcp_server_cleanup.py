from django.core.management.base import BaseCommand

from apps.mcp_server.services.maintenance import purge_expired_mcp_records


class Command(BaseCommand):
    help = (
        "Delete expired MCP authorization requests, authorization codes, access and refresh tokens and confirmation "
        "codes. Connections, the call log and recorded changes are kept. The background worker runs this hourly."
    )

    def handle(self, *args, **options):
        result = purge_expired_mcp_records()
        self.stdout.write(
            self.style.SUCCESS(
                "Removed {requests} authorization request(s), {codes} authorization code(s), {access_tokens} access "
                "token(s), {refresh_tokens} refresh token(s) and {confirmations} confirmation code(s).".format(**result)
            )
        )
