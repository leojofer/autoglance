"""The studies a change may cite: a small, hand-checked catalogue.

The rewrite model picks a source by id and never writes one, so a citation
can't be invented. Each entry was read at its URL on 2026-12-06 and its
`finding` says only what that source says. `backs` lists the op kinds the
finding can justify; the validator rejects a citation outside them.

To add a source: read it, write the finding in your own words with its own
numbers, pick the op kinds it really supports, and add a line to the table in
docs/sources.md saying how you checked it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from modal_app.schema import Op, Source


@dataclass(frozen=True)
class Entry:
    source: Source
    backs: frozenset[str]
    """Op kinds (`replace_text`, `restyle`, …) this finding can justify."""


def _entry(backs: str, **source: object) -> Entry:
    return Entry(Source.model_validate(source), frozenset(backs.split()))


CATALOGUE: tuple[Entry, ...] = (
    _entry(
        "move clone insert",
        id="nng-scrolling-attention",
        title="Scrolling and Attention",
        authors="Therese Fessenden",
        publisher="Nielsen Norman Group",
        year=2018,
        url="https://www.nngroup.com/articles/scrolling-and-attention/",
        finding="Eyetracking: 57% of page-viewing time is spent above the fold and 74% in the first two screenfuls.",
    ),
    _entry(
        "replace_text move insert",
        id="nng-f-pattern",
        title="F-Shaped Pattern For Reading Web Content",
        authors="Jakob Nielsen",
        publisher="Nielsen Norman Group",
        year=2006,
        url="https://www.nngroup.com/articles/f-shaped-pattern-reading-web-content-discovered/",
        finding="Eyetracking: people read the first two words of a line far more often than the third, "
        "so the most important information has to come first.",
    ),
    _entry(
        "replace_text remove",
        id="nng-how-users-read",
        title="How Users Read on the Web",
        authors="Jakob Nielsen",
        publisher="Nielsen Norman Group",
        year=1997,
        url="https://www.nngroup.com/articles/how-users-read-on-the-web/",
        finding="79% of test users scanned rather than read; cutting the word count about in half "
        "made the text 58% more usable.",
    ),
    _entry(
        "replace_text restyle insert",
        id="nng-layer-cake",
        title="The Layer-Cake Pattern of Scanning Content on the Web",
        authors="Kara Pernice",
        publisher="Nielsen Norman Group",
        year=2019,
        url="https://www.nngroup.com/articles/layer-cake-pattern-scanning/",
        finding="Eyetracking: scanning headings that stand out and describe their section is by far "
        "the most effective way people scan a page.",
    ),
    _entry(
        "restyle",
        id="nng-flat-ui",
        title="Flat UI Elements Attract Less Attention and Cause Uncertainty",
        authors="Kate Moran",
        publisher="Nielsen Norman Group",
        year=2017,
        url="https://www.nngroup.com/articles/flat-ui-less-attention-cause-uncertainty/",
        finding="Eyetracking: with weak visual cues that something is clickable, people took 22% longer "
        "and made 25% more fixations to find it.",
    ),
    _entry(
        "remove replace_text",
        id="nng-minimalist-design",
        title="Aesthetic and Minimalist Design (Usability Heuristic #8)",
        authors="Therese Fessenden",
        publisher="Nielsen Norman Group",
        year=2021,
        url="https://www.nngroup.com/articles/aesthetic-minimalist-design/",
        finding="Every extra unit of information competes with the relevant units and makes them less visible.",
    ),
    _entry(
        "insert move clone",
        id="nng-social-proof",
        title="Social Proof in the User Experience",
        authors="Jen Cardello",
        publisher="Nielsen Norman Group",
        year=2014,
        url="https://www.nngroup.com/articles/social-proof-ux/",
        finding="People look to what others did to guide their own behaviour, even when they say they don't.",
    ),
    _entry(
        "insert move",
        id="spiegel-online-reviews",
        title="How Online Reviews Influence Sales",
        authors="Medill Spiegel Research Center",
        publisher="Northwestern University",
        year=2017,
        url="https://spiegel.medill.northwestern.edu/How-Online-Reviews-Influence-Sales",
        finding="A product with five reviews was 270% more likely to be bought than one with none.",
    ),
    _entry(
        "move insert restyle",
        id="nng-show-price",
        title="State the Price to Give B2B Sites a Competitive Advantage",
        authors="Hoa Loranger",
        publisher="Nielsen Norman Group",
        year=2013,
        url="https://www.nngroup.com/articles/show-price/",
        finding="In usability studies, people left for competitors' sites when a site didn't show its prices.",
    ),
    _entry(
        "restyle",
        id="lindgaard-2006",
        title="Attention web designers: You have 50 milliseconds to make a good first impression!",
        authors="Gitte Lindgaard, Gary Fernandes, Cathy Dudek, J. Brown",
        publisher="Behaviour & Information Technology 25(2)",
        year=2006,
        url="https://doi.org/10.1080/01449290500330448",
        finding="People rated a page's visual appeal after 50 ms, and those ratings matched the ones "
        "they gave after looking longer.",
    ),
    _entry(
        "restyle",
        id="rello-2016",
        title="Make It Big! The Effect of Font Size and Line Spacing on Online Readability",
        authors="Luz Rello, Martin Pielot, Mari-Carmen Marcos",
        publisher="CHI 2016 (ACM)",
        year=2016,
        url="https://doi.org/10.1145/2858036.2858204",
        finding="Eyetracking with 104 readers: up to 18 pt, larger text was read faster and understood better.",
    ),
    _entry(
        "restyle move clone",
        id="fitts-1954",
        title="The information capacity of the human motor system in controlling the amplitude of movement",
        authors="Paul M. Fitts",
        publisher="Journal of Experimental Psychology 47(6)",
        year=1954,
        url="https://doi.org/10.1037/h0055392",
        finding="The time to hit a target grows with its distance and shrinks as the target gets bigger.",
    ),
)

SOURCES: dict[str, Entry] = {e.source.id: e for e in CATALOGUE}


def cited(ops: Iterable[Op]) -> list[Source]:
    """The sources these ops cite, once each, in order of first citation.
    Ids outside the catalogue are skipped; the validator rejects them first."""
    out: dict[str, Source] = {}
    for op in ops:
        if op.source_id in SOURCES and op.source_id not in out:
            out[op.source_id] = SOURCES[op.source_id].source
    return list(out.values())
