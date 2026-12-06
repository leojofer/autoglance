"""The one definition of every shape that crosses a process boundary.

TypeScript types in web/lib/schema.gen.ts are generated from this file by
`uv run python -m modal_app.gen_ts`. Edit here, then regenerate.
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, json_schema_serialization_defaults_required=True
    )


# ---- geometry -------------------------------------------------------------


class Size(Model):
    w: float
    h: float


class Box(Model):
    """Document coordinates in CSS px, origin at the page's top-left."""

    x: float
    y: float
    w: float
    h: float


# ---- page tree ------------------------------------------------------------

NodeId = Annotated[str, Field(pattern=r"^n\d+$")]
"""Stable within one capture. Mirrored as `data-ag-id` in the DOM snapshot."""

TokenId = Annotated[str, Field(pattern=r"^(c|t|r)\d+$")]
"""c = color, t = typography, r = radius."""

SectionRole = Literal[
    "header", "hero", "features", "social_proof", "pricing", "faq", "cta", "footer", "other"
]

NodeRole = Literal[
    "heading",
    "paragraph",
    "list",
    "list_item",
    "image",
    "video",
    "button",
    "link",
    "form",
    "input",
    "price",
    "testimonial",
    "logo",
    "nav",
    "group",
]


class StyleRefs(Model):
    """A node's computed style, expressed only as references into DesignTokens."""

    color: TokenId | None = None
    background: TokenId | None = None
    typography: TokenId | None = None
    radius: TokenId | None = None


class Node(Model):
    id: NodeId
    role: NodeRole
    tag: str
    text: str | None = None
    attrs: dict[str, str] = {}
    """Only href, src, alt, type, placeholder, aria-label, name."""
    box: Box
    style: StyleRefs = Field(default_factory=StyleRefs)
    children: list[Node] = []


class Section(Model):
    id: NodeId
    role: SectionRole
    box: Box
    children: list[Node]
    """The section's blocks: top-level meaningful nodes."""


class ColorToken(Model):
    id: TokenId
    value: str
    """`#rrggbb` or `#rrggbbaa`."""
    uses: int


class TypographyToken(Model):
    id: TokenId
    family: str
    size: float
    weight: int
    line_height: float
    uses: int


class RadiusToken(Model):
    id: TokenId
    value: float
    uses: int


class DesignTokens(Model):
    colors: list[ColorToken]
    typography: list[TypographyToken]
    radii: list[RadiusToken]
    spacing: list[float]
    """The page's vertical rhythm, ascending, deduplicated."""


class Price(Model):
    amount: float
    currency: str
    node_id: NodeId


class PageMeta(Model):
    url: str
    final_url: str
    title: str
    lang: str | None = None
    favicon: str | None = None
    prices: list[Price] = []
    primary_cta_ids: list[NodeId] = []


class PageTree(Model):
    meta: PageMeta
    viewport: Size
    page: Size
    tokens: DesignTokens
    sections: list[Section]


# ---- job events -----------------------------------------------------------


class LayoutBlock(Model):
    role: NodeRole
    box: Box


class PageFound(Model):
    t: Literal["page.found"] = "page.found"
    title: str
    favicon: str | None = None


class PageLayout(Model):
    """Sent before screenshots finish, so the UI can draw this page's skeleton."""

    t: Literal["page.layout"] = "page.layout"
    viewport: Size
    page: Size
    blocks: list[LayoutBlock]


class PageCaptured(Model):
    t: Literal["page.captured"] = "page.captured"
    fold: str
    full: str
    mobile: str
    thumb: str
    tree: str


ErrorCode = Literal["unreachable", "blocked", "login_wall", "timeout", "internal"]


class JobError(Model):
    t: Literal["error"] = "error"
    code: ErrorCode
    message: str


class JobDone(Model):
    """The pipeline's last event. `report` is the folded log, written just before it."""

    t: Literal["done"] = "done"
    report: str


JobEvent = Annotated[
    Union[PageFound, PageLayout, PageCaptured, JobError, JobDone], Field(discriminator="t")
]


class Envelope(Model):
    """One line of the event log. `seq` is the SSE id."""

    seq: int
    event: JobEvent


class Report(Model):
    """report.json: a finished job's event log folded into its final state."""

    id: str
    url: str
    found: PageFound | None = None
    layout: PageLayout | None = None
    captured: PageCaptured | None = None
    error: JobError | None = None


# ---- scoring ----------------------------------------------------------------
# Owned by modal_app/score. Fixation and Friction duplicate the crowd section's
# definitions field for field; keep one when the sections meet.


class Fixation(Model):
    x: float
    y: float
    """Page coordinates in CSS px, like Box."""
    duration_ms: float


FrictionKind = Literal[
    "cta_unseen", "cta_ignored", "depth_dropoff", "price_unseen", "segment_dropoff"
]


class Friction(Model):
    id: str
    kind: FrictionKind
    node_ids: list[NodeId]
    share_of_visitors: float
    """0–1, of the whole crowd."""
    summary: str


class FixationGrid(Model):
    """Attention over the whole page as cols × rows cells, row-major, summing to 1.

    Cell (c, r) covers x in [c·page.w/cols, (c+1)·page.w/cols), likewise for y.
    """

    cols: int
    rows: int
    page: Size
    weights: list[float]


class Metrics(Model):
    conversion_rate: float
    revenue_per_visitor: float | None
    """None when neither the page nor the user gave a price."""
    bounce_rate: float


class Deltas(Model):
    """after − before, in the metric's own unit (rates as fractions, not points)."""

    conversion_rate: float
    revenue_per_visitor: float | None
    bounce_rate: float


class Interval(Model):
    lo: float
    hi: float


class Intervals(Model):
    """95% paired-bootstrap intervals of each delta."""

    conversion_rate: Interval
    revenue_per_visitor: Interval | None
    bounce_rate: Interval


class AttentionMap(Model):
    t: Literal["attention.map"] = "attention.map"
    grid: FixationGrid


class CrowdMerged(Model):
    t: Literal["crowd.merged"] = "crowd.merged"
    grid: FixationGrid
    friction: list[Friction]


class Results(Model):
    """Numbers for exactly one op set; see ARCHITECTURE.md, State ownership."""

    t: Literal["results"] = "results"
    op_ids: list[str]
    before: Metrics
    after: Metrics
    delta: Deltas
    ci: Intervals


SCORING_EXPORTS = (AttentionMap, CrowdMerged, Results)
"""Not yet in JobEvent; gen_ts emits them so the UI can build against them."""
