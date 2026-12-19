from django.apps import AppConfig


class CliAdminConfig(AppConfig):
    """Migration-only compatibility app for the retired i2g-admin CLI backend.

    It defines no models, views or URLs; it only carries the ``cli_admin`` migrations so every deployed database
    can apply ``0002_retire_cli_admin``. See that migration for when this package can be deleted.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.cli_admin"
    label = "cli_admin"
    verbose_name = "CLI Admin (retired)"
