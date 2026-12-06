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
