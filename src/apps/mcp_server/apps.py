from django.apps import AppConfig


class McpServerConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.mcp_server"
    label = "mcp_server"
    verbose_name = "MCP Server"

    def ready(self):
        from .admin.urls import patch_admin_urls
        from .services.limits import register_limits
        from .services.oauth.owners import connect_receivers

        register_limits()
        # Deactivating an owner, removing their Admin access or changing their password revokes their grants.
        connect_receivers()
        # Site Settings → MCP Connections → "Connect an AI client" is a custom admin page.
        patch_admin_urls()
