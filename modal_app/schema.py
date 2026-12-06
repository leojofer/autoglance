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


class Report(Model):
    """report.json: a finished job's event log folded into its final state."""

    id: str
    url: str
    found: PageFound | None = None
    layout: PageLayout | None = None
    captured: PageCaptured | None = None
    error: JobError | None = None


# ---- crowd ----------------------------------------------------------------
# Personas, visits and the crowd.* events. Owned by modal_app/crowd/.
# crowd.hero and crowd.visit are exported here but not yet in the Envelope union.

Unit = Annotated[float, Field(ge=0, le=1)]

IntentStage = Literal["unaware", "problem_aware", "comparing", "ready"]
AgeBand = Literal["18-24", "25-34", "35-44", "45-54", "55-64", "65+"]
Device = Literal["desktop", "mobile"]
Connection = Literal["slow", "average", "fast"]
ReadingStyle = Literal["scanner", "reader"]


class Range(Model):
    lo: float
    hi: float


class Segment(Model):
    name: str
    weight: Unit
    """Share of the crowd. Weights are normalised when sampling."""
    intent_stage: IntentStage
    patience_s: Range
    """Attention budget in seconds."""
    scanner_share: Unit
    """Reading style mix: the share of scanners; the rest are readers."""
    familiarity: Unit
    price_sensitivity: Unit
    trust_threshold: Unit
    base_propensity: Unit


class AudienceGuess(Model):
    category: str
    market: Literal["b2b", "b2c"]
    price_point: Literal["free", "low", "mid", "high"]
    language: str
    """BCP 47, e.g. `en`."""
    country: str
    """ISO 3166-1 alpha-2, e.g. `US`."""
    segments: list[Segment] = Field(min_length=3, max_length=6)


class PersonaContext(Model):
    age_band: AgeBand
    device: Device
    viewport: Size
    connection: Connection


class Behaviour(Model):
    intent_stage: IntentStage
    patience_s: float
    reading_style: ReadingStyle
    familiarity: Unit
    price_sensitivity: Unit
    trust_threshold: Unit
    propensity: Unit


class Knobs(Model):
    """Simulation inputs derived from the traits. See ARCHITECTURE.md, Personas step 3."""

    step_budget: int
    """Most viewports this person looks at."""
    scanpath_len: int
    """Most fixations per viewport, fed to the eye model."""
    dwell_text: float
    dwell_image: float
    """Multipliers on fixation duration over text and over images."""
    prior_convert: Unit
    """The P(convert) the LLM adjusts, rather than inventing a number."""
    needs_to_see: list[str]
    legibility_penalty: Unit
    """How much small text and low contrast cost this person."""


class Persona(Model):
    id: str
    """`p000`…, stable within one crowd."""
    seed: int
    segment: str
    context: PersonaContext
    behaviour: Behaviour
    knobs: Knobs
    name: str = ""
    bio: str = ""
    avatar: str
    """One emoji, from age band and segment."""


class Fixation(Model):
    x: float
    y: float
    """Page px, origin at the page's top-left (mobile page px for mobile visitors)."""
    duration_ms: float


class ScrollAction(Model):
    kind: Literal["scroll"] = "scroll"


class ClickAction(Model):
    kind: Literal["click"] = "click"
    node_id: NodeId


class LeaveAction(Model):
    kind: Literal["leave"] = "leave"
    reason: str


VisitAction = Annotated[Union[ScrollAction, ClickAction, LeaveAction], Field(discriminator="kind")]

VisitOutcome = Literal["converted", "left", "bounced"]


class VisitStep(Model):
    viewport: int
    """Index of the viewport tile, 0 = above the fold."""
    action: VisitAction
    monologue: str
    p_convert: Unit


class VisitResult(Model):
    persona_id: str
    steps: list[VisitStep]
    outcome: VisitOutcome
    """bounced = left on the first viewport; converted = clicked a call to action."""
    fixations: list[Fixation]


class CrowdHero(Model):
    t: Literal["crowd.hero"] = "crowd.hero"
    persona: Persona
    scanpath: list[Fixation]


class CrowdVisit(Model):
    t: Literal["crowd.visit"] = "crowd.visit"
    i: int
    avatar: str
    segment: str
    fixations: list[Fixation]
    outcome: VisitOutcome


CROWD_EXPORTS = (AudienceGuess, VisitResult)
"""Not events; gen_ts emits them so the UI can build against them."""


# ---- scoring ----------------------------------------------------------------
# Owned by modal_app/score. Fixation (above, in the crowd section) is shared.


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


# ---- event log ----------------------------------------------------------------


JobEvent = Annotated[
    Union[
        PageFound,
        PageLayout,
        PageCaptured,
        AttentionMap,
        CrowdHero,
        CrowdVisit,
        CrowdMerged,
        Results,
        JobError,
        JobDone,
    ],
    Field(discriminator="t"),
]


class Envelope(Model):
    """One line of the event log. `seq` is the SSE id."""

    seq: int
    event: JobEvent
