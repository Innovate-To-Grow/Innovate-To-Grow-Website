from django.apps import AppConfig


class DynamicFormsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.dynamic_forms"
    label = "dynamic_forms"
    verbose_name = "Dynamic Forms"

    def ready(self):
        from .services.cms_link.blocks import register_block_extension

        # The CMS "dynamic_form" block validates its form reference through this app.
        register_block_extension()
