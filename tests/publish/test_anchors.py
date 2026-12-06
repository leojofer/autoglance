"""Anchors read from the snapshot must be what embed.js computes on the live page."""

import re
from pathlib import Path

from modal_app.publish.anchors import anchors, parse, path_of, text_hash, text_of

FIXTURE = Path(__file__).parents[2] / "fixtures" / "capture" / "buildingasecondbrain"


def test_hash_matches_embed_js():
    # Values computed by embed.js's `hash` in Node: FNV-1a over UTF-16 units.
    assert text_hash("") == "811c9dc5"
    assert text_hash("a") == "e40c292c"
    assert text_hash("Join over 25,000 people") == "60cd94e1"
    assert text_hash("Grüße 😀 é") == "a61b13ca", "a character outside the BMP is two UTF-16 units"


def test_text_collapses_whitespace_and_skips_code():
    root = parse("<body><div id=x> Save\n\t<b>50%</b>&nbsp; today <script>var a = 1</script><style>p{}</style></div></body>")
    div = next(e for e in root.elements() if e.tag == "body")
    (div,) = div.elements()
    assert text_of(div) == "Save 50% today"


def test_path_counts_same_tag_siblings_and_skips_injected_tags():
    root = parse(
        "<html><body><script></script><div></div><link rel=x><p>a</p><div><span></span><span id=t>b</span></div></body></html>"
    )
    body = next(e for e in next(root.elements()).elements() if e.tag == "body")
    target = next(e for d in body.elements() for e in d.elements() if e.attrs.get("id") == "t")
    assert path_of(target, body) == [("div", 1), ("span", 1)]


def test_every_captured_node_gets_an_anchor():
    html = (FIXTURE / "snapshot.html").read_text()
    ids = set(re.findall(r'data-ag-id="(n\d+)"', html))
    found = anchors(html, ids)
    assert set(found) == ids
    h1 = found["n36"]
    assert h1.tag == "h1" and h1.path[-1] == ("h1", 0)
    assert h1.text_hash == text_hash(
        "A Proven Method to Organize Your Digital Life and Unlock Your Creative Potential"
    )


def test_unknown_ids_are_left_out():
    assert anchors("<html><body><p data-ag-id='n1'>x</p></body></html>", {"n1", "n2"}).keys() == {"n1"}
