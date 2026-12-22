"""Content tools for what I2G Admin changes on its own pages and buttons rather than through a record's form: a
schedule's winners display (D-2), CMS asset uploads (D-4), page copies, the news feed sync and the sponsor scan (D-9).
Each one goes through the same form or service as its page or button in I2G Admin."""

from . import assets, news, pages, sponsors, winners  # noqa: F401  (registers the tools)
