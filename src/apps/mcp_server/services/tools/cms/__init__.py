"""CMS tools: read, create and edit pages and their blocks through the same admin form and block writer the I2G
Admin page editor uses, with every write logged in the admin history and snapshotted for rollback."""

from . import blocks, delete, pages, read  # noqa: F401  (registers the tools)
