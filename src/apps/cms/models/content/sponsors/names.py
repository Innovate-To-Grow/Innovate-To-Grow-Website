"""How sponsor organization names written in the project sheets are compared."""

import re
import unicodedata

_WORD_RE = re.compile(r"\w+")
MAX_KEY_LENGTH = 255

# Placeholder values the sheets use instead of an organization; a scan never turns them into sponsors.
PLACEHOLDER_NAMES = frozenset({"n a", "na", "none", "tbd", "tba", "unknown"})


def normalize_organization_name(name: str) -> str:
    """The matching key for an organization name: case, punctuation and spacing are ignored.

    "Foo, Inc." and "foo inc" share a key; "Foo Inc" and "Foo Incorporated" do not (staff merge those in the admin).
    """
    text = unicodedata.normalize("NFKC", str(name or "")).casefold().replace("&", " and ")
    # "&" -> "and" and NFKC can lengthen a 255-character sheet value: keep the key within its column.
    return " ".join(_WORD_RE.findall(text))[:MAX_KEY_LENGTH].strip()
