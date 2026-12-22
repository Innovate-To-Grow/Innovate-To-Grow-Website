"""Schedule buttons on the archived event pages filter the page's own project table (s18-03, s18-04)."""

import re
from collections import Counter
from pathlib import Path

import pytest
from app import EVENT_TEMPLATES

SCRIPTS = Path(__file__).resolve().parent.parent / "static" / "js" / "events"
COMMENT = re.compile(r"<!--.*?-->", re.S)
ELEMENT_ID = re.compile(r"""\bid\s*=\s*["']([^"']+)["']""")
PASSVALUE = re.compile(r"""passvalue\(\s*'([^']*)'\s*\)""")


def test_no_event_script_leaves_the_archive_for_the_retired_site():
    offenders = [
        path.relative_to(SCRIPTS).as_posix()
        for path in sorted(SCRIPTS.rglob("*.js"))
        if re.search(r"location\s*=\s*['\"]https?://innovatetogrow\.ucmerced\.edu", path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


@pytest.mark.parametrize("page", sorted(EVENT_TEMPLATES))
def test_every_schedule_button_names_one_element(client, page):
    html = COMMENT.sub("", client.get(f"/{page}.html").get_data(as_text=True))
    ids = Counter(ELEMENT_ID.findall(html))
    broken = sorted({slot for slot in PASSVALUE.findall(html) if ids[slot] != 1})
    assert broken == []
