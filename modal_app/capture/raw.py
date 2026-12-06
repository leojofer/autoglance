"""The shape collect.js returns, parsed once at the page boundary."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, TypeAdapter

from modal_app.schema import Box, NodeId


class RawStyle(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    color: str | None
    """`rgba(r,g,b,a)` as rasterized by the browser, or None when transparent."""
    background: str | None
    font_family: str
    font_size: float
    font_weight: int
    line_height: str
    """Computed value: `normal` or `<n>px`."""
    radius: str
    """Computed border-top-left-radius: `<n>px` or `<n>%`."""


class RawNode(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: NodeId
    parent: NodeId | None
    tag: str
    aria_role: str | None
    text: str
    attrs: dict[str, str]
    box: Box
    style: RawStyle


RawNodes = TypeAdapter(list[RawNode])
