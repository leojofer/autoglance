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


# ---- crowd ----------------------------------------------------------------
# Personas, visits and the crowd.* events. Owned by modal_app/crowd/.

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
    """Page px, origin at the page's top-left. In a VisitResult, a mobile visitor's are in
    mobile page px; every event carries desktop page px."""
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
    """On the desktop fold, whatever the hero's device: it animates over the desktop screenshot."""
    simulated: bool = False
    """True when a stand-in model (not the real eye model or LLM) produced it."""


class CrowdVisit(Model):
    t: Literal["crowd.visit"] = "crowd.visit"
    i: int
    avatar: str
    segment: str
    fixations: list[Fixation]
    """Desktop page px, mobile visitors' included."""
    outcome: VisitOutcome
    simulated: bool = False
    """True when a stand-in model (not the real eye model or LLM) produced it."""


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
    simulated: bool = False
    """True when a stand-in model (not the real eye model or LLM) produced it."""


class CrowdMerged(Model):
    t: Literal["crowd.merged"] = "crowd.merged"
    grid: FixationGrid
    friction: list[Friction]
    simulated: bool = False
    """True when a stand-in model (not the real eye model or LLM) produced it."""


class Results(Model):
    """Numbers for exactly one op set; see ARCHITECTURE.md, State ownership."""

    t: Literal["results"] = "results"
    op_ids: list[str]
    before: Metrics
    after: Metrics
    delta: Deltas
    ci: Intervals
    simulated: bool = False
    """True when a stand-in model (not the real eye model or LLM) produced it."""


# ---- rewrite ops ----------------------------------------------------------
# Friction comes from the scoring section above.
# Stage 6 proposes these, stage 7 renders them. Self-contained: nothing above
# refers to this section.

OpId = Annotated[str, Field(pattern=r"^o[1-9]\d{0,2}$")]
"""o1 … o999. The number also fixes the ids of the nodes the op creates."""

FrictionId = Annotated[str, Field(min_length=1, max_length=32)]

OneLine = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^\n]*$")]

PageText = Annotated[str, Field(max_length=2000)]

InsertRole = Literal["heading", "paragraph", "list", "list_item", "button", "link", "price", "testimonial", "group"]
"""Roles a new block may have. Media and form controls can't be built from nothing."""


class InsertBlock(Model):
    """A new block, built only from roles and tokens already on the page.
    `like` borrows the tag and CSS classes of an existing node of the same role,
    so the block looks native. `href` must be a link already on the page."""

    role: InsertRole
    text: PageText | None = None
    like: NodeId | None = None
    href: str | None = None
    style: StyleRefs = Field(default_factory=StyleRefs)
    children: list[InsertBlock] = []


class CloneOverrides(Model):
    text: PageText | None = None
    style: StyleRefs = Field(default_factory=StyleRefs)


SourceId = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=40)]
"""An id in the curated catalogue, modal_app/rewrite/sources.py."""


class Source(Model):
    """A published study or article a change cites. Only ever copied from the
    curated catalogue, never written by a model, so it can't be made up."""

    id: SourceId
    title: str
    authors: str
    publisher: str
    """The journal, proceedings or site it appeared in."""
    year: int
    url: str
    finding: OneLine
    """What it found, in one plain line, as checked against the source."""


class _Op(Model):
    op_id: OpId
    rationale: OneLine
    friction_id: FrictionId | None = None
    source_id: SourceId | None = None
    """The catalogue source that backs this change. The rewrite requires one."""


class ReplaceText(_Op):
    op: Literal["replace_text"] = "replace_text"
    id: NodeId
    text: PageText


class Restyle(_Op):
    op: Literal["restyle"] = "restyle"
    id: NodeId
    token_refs: StyleRefs


class Move(_Op):
    op: Literal["move"] = "move"
    id: NodeId
    after_id: NodeId


class Clone(_Op):
    op: Literal["clone"] = "clone"
    id: NodeId
    after_id: NodeId
    overrides: CloneOverrides = Field(default_factory=CloneOverrides)


class Insert(_Op):
    op: Literal["insert"] = "insert"
    after_id: NodeId
    block: InsertBlock


class Remove(_Op):
    op: Literal["remove"] = "remove"
    id: NodeId


Op = Annotated[Union[ReplaceText, Restyle, Move, Clone, Insert, Remove], Field(discriminator="op")]


class RewriteOutput(Model):
    """What the rewrite call must return (JSON-constrained)."""

    ops: list[Op]


RejectReason = Literal[
    "duplicate_op_id",
    "unknown_id",
    "removed_id",
    "conflict",
    "off_palette",
    "empty_restyle",
    "inside_itself",
    "interactive_nesting",
    "removes_primary_cta",
    "empty_text",
    "text_too_long",
    "not_text_leaf",
    "unknown_role",
    "unknown_href",
    "missing_source",
    "unknown_source",
    "unfit_source",
]


class Rejection(Model):
    """Why the validator dropped an op. Fed back to the model on the one retry."""

    op_id: str
    reason: RejectReason
    detail: str


class PageVersion(Model):
    """One of the versions the rewrite generated, rendered. The pipeline tests each on the crowd."""

    t: Literal["page.version"] = "page.version"
    i: int
    focus: str
    """What this version set out to fix, in a few words: "Clearer promise"."""
    ops: list[Op]
    fold: str
    full: str
    sources: list[Source] = []
    simulated: bool = False
    """True when a stand-in model (not the real eye model or LLM) produced it."""


class VersionScored(Model):
    """How one version did with the same visitors. The best one becomes `page.improved`."""

    t: Literal["version.scored"] = "version.scored"
    i: int
    conversion_rate: float
    delta: float
    """Change in conversion rate from the original page."""
    simulated: bool = False
    """True when a stand-in model (not the real eye model or LLM) produced it."""


class PageImproved(Model):
    t: Literal["page.improved"] = "page.improved"
    version: int | None = None
    """The `page.version` this is: the one that converted best."""
    ops: list[Op]
    fold: str
    full: str
    preview: str
    """The live improved page. The improved fold until the preview Worker exists."""
    sources: list[Source] = []
    """Every source the ops cite, once each, copied from the catalogue."""
    simulated: bool = False
    """True when a stand-in model (not the real eye model or LLM) produced it."""


REWRITE_EXPORTS = (RewriteOutput, Rejection)
"""Not events; gen_ts emits them so the UI can build against them."""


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
        PageVersion,
        VersionScored,
        PageImproved,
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


class Report(Model):
    """report.json: a finished job's event log folded into its final state."""

    id: str
    url: str
    found: PageFound | None = None
    layout: PageLayout | None = None
    captured: PageCaptured | None = None
    attention: AttentionMap | None = None
    hero: CrowdHero | None = None
    visits: list[CrowdVisit] = []
    merged: CrowdMerged | None = None
    versions: list[PageVersion] = []
    scores: list[VersionScored] = []
    improved: PageImproved | None = None
    results: Results | None = None
    error: JobError | None = None
