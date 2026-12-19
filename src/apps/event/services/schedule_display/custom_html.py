"""Custom HTML blocks in the winners section: ``winners_display["custom_html"]``, a list of at most 10 blocks.

A block is ``{"id", "position", "html", "enabled"}``. ``position`` names one of six fixed points of the section, listed
in ``CUSTOM_HTML_POSITIONS`` in the order they render; blocks at the same point render in list order. A point beside a
part that is hidden (the grand awards, say) stays where it is, so the blocks keep their order among themselves and
around the parts that are shown. Blocks never make the section appear on their own: it shows only with winners.

The HTML is stored as the admin typed it, comments included, and sanitized on its way out: the public schedule API (only
while visitors see the section) and the live preview send just the switched-on blocks, cleaned by the CMS's rich-text
sanitizer (its tags and attributes: no scripts, no ``style=``, no ``on…=`` handlers, no ``javascript:`` links), and
leave out a block that is blank once cleaned. The SPA cleans the HTML again (``SafeHtml``, DOMPurify), as for CMS HTML.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter
from html.parser import HTMLParser
from typing import Any

from django.utils.text import normalize_newlines

CUSTOM_HTML_POSITION_LABELS = {
    "before_heading": "Before the heading",
    "after_heading": "After the heading",
    "after_grand_awards": "After the grand awards",
    "between_grand_and_tracks": "Before the track winners",
    "after_track_winners": "After the track winners",
    "end_of_section": "At the end of the winners section",
}
CUSTOM_HTML_POSITIONS = tuple(CUSTOM_HTML_POSITION_LABELS)
CUSTOM_HTML_DEFAULT_POSITION = "end_of_section"
CUSTOM_HTML_MAX_BLOCKS = 10
CUSTOM_HTML_MAX_LENGTH = 20_000  # characters of one block's HTML
CUSTOM_HTML_ID_MAX_LENGTH = 40

# What a new block starts with on the Winners display page. Apart from its comments it passes the sanitizer unchanged
# (a test pins that), and it uses classes, not style="…", which the sanitizer removes.
CUSTOM_HTML_EXAMPLE = """\
<!-- Example: a thank-you box. Change the words and the link, or replace it all. -->
<!-- Allowed: headings, paragraphs, lists, links, images, tables and class="...". -->
<!-- Left out on the site: scripts, style="...", on...= attributes and javascript: links. -->
<div class="itg-well schedule-winners-custom-center">
  <p><strong>Thank you to our sponsors and judges!</strong></p>
  <p>Their support makes these awards possible.
    <a href="/acknowledgement">Meet our partners and sponsors</a></p>
</div>
"""

_BLOCK_ID = re.compile(rf"[A-Za-z0-9_-]{{1,{CUSTOM_HTML_ID_MAX_LENGTH}}}")


def _block(item: Any) -> dict | None:
    if not isinstance(item, dict):
        return None
    position, html, enabled = item.get("position"), item.get("html"), item.get("enabled")
    if position not in CUSTOM_HTML_POSITIONS or not isinstance(html, str):
        return None
    return {
        "id": item.get("id"),
        "position": position,
        "html": normalize_newlines(html)[:CUSTOM_HTML_MAX_LENGTH],
        "enabled": enabled is None or enabled is True,  # a switched-off block never shows by mistake
    }


def _with_unique_ids(blocks: list[dict]) -> list[dict]:
    """Each block keeps its id if valid and not taken by an earlier block; the others get the first free block-<n>."""
    taken = set()
    for block in blocks:
        block_id = block["id"]
        if isinstance(block_id, str) and _BLOCK_ID.fullmatch(block_id) and block_id not in taken:
            taken.add(block_id)
        else:
            block["id"] = None
    free = (name for name in (f"block-{number}" for number in itertools.count(1)) if name not in taken)
    for block in blocks:
        if block["id"] is None:
            block["id"] = next(free)
    return blocks


def normalize_custom_html(value: Any) -> list[dict]:
    """The valid blocks of a stored list, the first ``CUSTOM_HTML_MAX_BLOCKS`` of them. A block that is not an object, or
    whose position is unknown or whose HTML is not text, is dropped; HTML is cut to ``CUSTOM_HTML_MAX_LENGTH`` with
    ``\\n`` line breaks; a block is on when ``enabled`` is missing or true, and off for any other value."""
    blocks = (_block(item) for item in (value if isinstance(value, list) else []))
    return _with_unique_ids(list(itertools.islice(filter(None, blocks), CUSTOM_HTML_MAX_BLOCKS)))


def sanitize_custom_html(html: str) -> str:
    """``html`` as the site may show it: cleaned by the CMS's rich-text sanitizer (comments go too), then trimmed."""
    # The event app sits below the CMS, so the import waits for the call (an exception recorded in
    # scripts/ci/python_dependencies/python_dependencies.toml): one sanitizer and one allowlist for the whole site.
    from apps.cms.services.sanitization.sanitize import sanitize_html

    return sanitize_html(html).strip()


def publish_custom_html(blocks: list[dict]) -> list[dict]:
    """The blocks visitors get: the switched-on ones, sanitized, leaving out each one that is blank once sanitized."""
    published = []
    for block in blocks:
        html = sanitize_custom_html(block["html"]) if block["enabled"] else ""
        if html:
            published.append({**block, "html": html})
    return published


class _Markup(HTMLParser):
    """How often each tag and each attribute name occurs in an HTML string."""

    def __init__(self, html: str):
        super().__init__()
        self.found: Counter = Counter()
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.found[f"<{tag}>"] += 1
        self.found.update(f"{name}=" for name, _value in attrs)


def removed_markup(raw: str, cleaned: str) -> list[str]:
    """The tags and attributes of ``raw`` that the sanitizer left out of ``cleaned``, e.g. ``["<script>", "onclick="]``.
    None when Python's parser gives up on the markup (older versions raise on input such as ``<![x[``): the notes are
    advice, and must never break the page."""
    try:
        return list(_Markup(raw).found - _Markup(cleaned).found)
    except AssertionError:
        return []


def custom_html_notes(blocks: list[dict], published: list[dict]) -> list[dict]:
    """For each switched-on block: what the site leaves out of it, and whether it ends up empty (so not shown)."""
    cleaned = {block["id"]: block["html"] for block in published}
    notes = []
    for number, block in enumerate(blocks, start=1):
        if not block["enabled"]:
            continue
        name = f"Custom HTML block {number} ({CUSTOM_HTML_POSITION_LABELS[block['position']].lower()})"
        html = cleaned.get(block["id"], "")
        removed = removed_markup(block["html"], html)
        if removed:
            notes.append({"level": "warning", "text": f"{name}: the site leaves out {', '.join(removed)}."})
        if not html:
            notes.append({"level": "info", "text": f"{name} is empty, so it is not shown."})
    return notes
