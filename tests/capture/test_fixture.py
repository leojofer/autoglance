"""The committed real capture the web app replays must stay valid."""

import re
from pathlib import Path

import pytest

from modal_app.schema import Envelope, PageTree

FIXTURES = sorted((Path(__file__).parents[2] / "fixtures" / "capture").iterdir())


@pytest.mark.parametrize("d", FIXTURES, ids=lambda d: d.name)
def test_fixture_validates(d: Path):
    events = [Envelope.model_validate_json(line) for line in (d / "events.ndjson").read_text().splitlines()]
    assert [e.event.t for e in events] == ["page.found", "page.layout", "page.captured"]
    done = events[-1].event
    for name in (done.fold, done.full, done.mobile, done.thumb, done.tree, "snapshot.html"):
        assert (d / name).is_file()
    tree = PageTree.model_validate_json((d / done.tree).read_text())
    stamped = set(re.findall(r'data-ag-id="(n\d+)"', (d / "snapshot.html").read_text()))
    stack = [n for s in tree.sections for n in s.children]
    while stack:
        n = stack.pop()
        assert n.id in stamped
        stack.extend(n.children)
