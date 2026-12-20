from django.core.management.base import BaseCommand

from apps.mcp_server.services.maintenance import purge_expired_mcp_records
from apps.mcp_server.services.maintenance.purge import retention_days


class Command(BaseCommand):
    help = (
        "Delete expired MCP authorization requests, authorization codes and access and refresh tokens, and the call "
        "log, recorded changes and approval requests older than MCP_AUDIT_RETENTION_DAYS (default 90). Connections "
        "are kept. The background worker runs this hourly."
    )

    def handle(self, *args, **options):
        result = purge_expired_mcp_records()
        self.stdout.write(
            self.style.SUCCESS(
                "Removed {requests} authorization request(s), {codes} authorization code(s), {access_tokens} access "
                "token(s) and {refresh_tokens} refresh token(s); past the {days}-day retention: {calls} call(s), "
                "{changes} change(s) and {approvals} approval request(s).".format(days=retention_days(), **result)
            )
        )
