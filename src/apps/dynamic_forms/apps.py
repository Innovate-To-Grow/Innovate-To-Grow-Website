from django.apps import AppConfig


class DynamicFormsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.dynamic_forms"
    label = "dynamic_forms"
    verbose_name = "Dynamic Forms"

    def ready(self):
        from .services.cms_link.blocks import register_block_extension
        from .services.exports.jobs import register_export_jobs
        from .services.exports.upkeep import connect_file_cleanup

        # The CMS "dynamic_form" block validates its form reference through this app.
        register_block_extension()
        # Response exports run as the ``dynamic_forms.export_responses`` background job.
        register_export_jobs()
        # Deleting an upload or export row removes its private file once the deletion commits.
        connect_file_cleanup()
