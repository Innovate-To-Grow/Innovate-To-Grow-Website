"""Schedule buttons on the archived event pages filter the page's own project table (s18-03)."""

import re
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "static" / "js" / "events"


def test_no_event_script_leaves_the_archive_for_the_retired_site():
    offenders = [
        path.relative_to(SCRIPTS).as_posix()
        for path in sorted(SCRIPTS.rglob("*.js"))
        if re.search(r"location\s*=\s*['\"]https?://innovatetogrow\.ucmerced\.edu", path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
