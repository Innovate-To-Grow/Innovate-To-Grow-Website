"""Every MCP tool. Importing a family registers its tools:

- ``admin``: generic tools generated from the registered ModelAdmins (list/describe models, search, get, create,
  update, delete, admin actions), through each admin's own forms, permissions and save hooks;
- ``cms``: CMS pages and their blocks;
- ``members``: finding members and their contact details.
"""

from . import admin, cms, members  # noqa: F401  (registers the tools)
from .core import all_tools, get_tool

__all__ = ["all_tools", "get_tool"]
