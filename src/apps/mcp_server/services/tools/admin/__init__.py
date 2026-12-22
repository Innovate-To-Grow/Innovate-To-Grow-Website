"""Generic tools generated from the registered ModelAdmins, the bulk of the MCP tool surface.

They reach every model I2G Admin registers that the shared safe_orm denylist and the MCP denylist allow
(``bridge.exposure``), and they act through each ModelAdmin's own hooks — queryset, search, forms, permissions,
save, delete, actions and history — so an AI can do no more, and nothing differently, than the connection's owner
could in the admin. Importing the subpackages registers the tools.
"""

from . import catalog, records, writes  # noqa: F401  (registers the tools)
