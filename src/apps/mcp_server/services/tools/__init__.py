"""Every MCP tool. Importing a family registers its tools:

- ``admin``: generic tools generated from the registered ModelAdmins (list/describe models, search, get, create,
  update, delete, admin actions), through each admin's own forms, permissions and save hooks;
- ``cms``: CMS pages and their blocks;
- ``content``: what I2G Admin changes on its own pages and buttons (winners display, asset uploads, page copies, the
  news feed sync, the sponsor scan);
- ``delivery``: campaign delivery, ticket emails and registration sheet synchronization through background jobs, a
  test email to the caller and the email monitoring summary;
- ``jobs``: the status and safe retry of Google Sheet sync background jobs;
- ``members``: finding members and their contact details;
- ``sheets``: Google Sheet syncs (member sheet, project schedule, past projects) with previews and revisions.
"""

from . import admin, cms, content, delivery, jobs, members, sheets  # noqa: F401  (registers the tools)
from .core import all_tools, get_tool

__all__ = ["all_tools", "get_tool"]
