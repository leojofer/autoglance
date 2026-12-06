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


JobEvent = Annotated[
    Union[PageFound, PageLayout, PageCaptured, JobError], Field(discriminator="t")
]


class Envelope(Model):
    """One line of the event log. `seq` is the SSE id."""

    seq: int
    event: JobEvent


# ---- rewrite ops ----------------------------------------------------------
# Stage 6 proposes these, stage 7 renders them. Self-contained: nothing above
# refers to this section. PageImproved is not in JobEvent yet.

OpId = Annotated[str, Field(pattern=r"^o[1-9]\d{0,2}$")]
"""o1 … o999. The number also fixes the ids of the nodes the op creates."""

FrictionId = Annotated[str, Field(min_length=1, max_length=32)]

OneLine = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^\n]*$")]

PageText = Annotated[str, Field(max_length=2000)]

InsertRole = Literal["heading", "paragraph", "list", "list_item", "button", "link", "price", "testimonial", "group"]
"""Roles a new block may have. Media and form controls can't be built from nothing."""


class Friction(Model):
    """One problem the crowd hit, pinned to the nodes it is about."""

    id: FrictionId
    kind: str
    node_ids: list[NodeId]
    share_of_visitors: float = Field(ge=0, le=1)
    summary: OneLine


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


class _Op(Model):
    op_id: OpId
    rationale: OneLine
    friction_id: FrictionId | None = None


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
]


class Rejection(Model):
    """Why the validator dropped an op. Fed back to the model on the one retry."""

    op_id: str
    reason: RejectReason
    detail: str


class PageImproved(Model):
    t: Literal["page.improved"] = "page.improved"
    ops: list[Op]
    fold: str
    full: str
    preview: str
