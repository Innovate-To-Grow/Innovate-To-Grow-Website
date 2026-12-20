"""Behaviour every dynamic forms ModelAdmin shares: no generic data export, no unguarded bulk delete."""


class NoGenericExportMixin:
    """Remove ``export_data`` (``DataExportMixin`` adds it to every admin; it would export raw answers and storage
    keys without any form capability check or audit) and Django's ``delete_selected`` (deletions go through
    audited, capability-checked pages)."""

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("export_data", None)
        actions.pop("delete_selected", None)
        return actions
