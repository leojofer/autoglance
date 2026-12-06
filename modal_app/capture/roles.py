"""Lookup tables that turn raw DOM facts into node and section roles."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from modal_app.capture.raw import RawNode
from modal_app.schema import NodeRole, SectionRole

# ---- prices ---------------------------------------------------------------

CURRENCIES = {
    "US$": "USD", "A$": "AUD", "C$": "CAD", "$": "USD", "€": "EUR", "£": "GBP",
    "¥": "JPY", "₹": "INR", "USD": "USD", "EUR": "EUR", "GBP": "GBP", "CAD": "CAD",
    "AUD": "AUD", "CHF": "CHF", "JPY": "JPY", "INR": "INR",
}
_SYM = "|".join(re.escape(s) for s in sorted(CURRENCIES, key=len, reverse=True))
_AMT = r"\d{1,3}(?:[.,  ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
PRICE_RE = re.compile(
    rf"(?<![A-Za-z])(?P<s1>{_SYM})\s?(?P<a1>{_AMT})|(?P<a2>{_AMT})\s?(?P<s2>{_SYM})(?![A-Za-z])"
)
PRICE_MAX_TEXT = 40
PRICE_MAX_OTHER_LETTERS = 12
"""`$29 per user/month` is a price; `Free shipping over $50` is not."""


def parse_amount(s: str) -> float:
    """`1,299` and `1.299` are thousands; `29,99` and `29.99` are decimals."""
    s = s.replace("\u00a0", "").replace(" ", "")
    last = max(s.rfind("."), s.rfind(","))
    if last != -1 and len(s) - last - 1 in (1, 2):
        return float(re.sub(r"[.,]", "", s[:last]) + "." + s[last + 1 :])
    return float(re.sub(r"[.,]", "", s))


def find_price(text: str) -> tuple[float, str] | None:
    if not text or len(text) > PRICE_MAX_TEXT:
        return None
    m = PRICE_RE.search(text)
    if not m:
        return None
    rest = text[: m.start()] + text[m.end() :]
    if sum(c.isalpha() for c in rest) > PRICE_MAX_OTHER_LETTERS:
        return None
    sym = m["s1"] or m["s2"]
    return parse_amount(m["a1"] or m["a2"]), CURRENCIES[sym]


# ---- node roles -----------------------------------------------------------

TAG_ROLES: dict[str, NodeRole] = {
    **{f"h{i}": "heading" for i in range(1, 7)},
    "p": "paragraph",
    "ul": "list", "ol": "list", "dl": "list", "menu": "list",
    "li": "list_item", "dt": "list_item", "dd": "list_item",
    "img": "image", "svg": "image", "picture": "image", "canvas": "image",
    "video": "video",
    "button": "button", "summary": "button",
    "a": "link",
    "form": "form",
    "input": "input", "select": "input", "textarea": "input",
    "nav": "nav",
    "blockquote": "testimonial",
}

ARIA_ROLES: dict[str, NodeRole] = {
    "button": "button", "link": "link", "navigation": "nav", "heading": "heading",
    "img": "image", "list": "list", "listitem": "list_item", "form": "form",
    "search": "form", "textbox": "input", "searchbox": "input", "combobox": "input",
}

INPUT_TYPE_ROLES: dict[str, NodeRole] = {
    "submit": "button", "button": "button", "reset": "button", "image": "button",
}

VIDEO_HOSTS = re.compile(r"youtube|youtu\.be|vimeo|wistia|loom|vidyard|videoask", re.I)
LOGO_RE = re.compile(r"logo", re.I)


def _logo(n: RawNode) -> bool:
    if n.tag not in ("img", "svg", "picture"):
        return False
    hay = " ".join(n.attrs.get(k, "") for k in ("alt", "src", "aria-label"))
    return bool(LOGO_RE.search(hay))


def _filled_link(n: RawNode) -> bool:
    """An <a> painted like a button."""
    return n.tag == "a" and n.style.background is not None and bool(n.text)


# Checked before the tag and ARIA tables. First match wins.
NODE_RULES: list[tuple[Callable[[RawNode], bool], NodeRole]] = [
    (lambda n: find_price(n.text) is not None, "price"),
    (_logo, "logo"),
    (lambda n: n.tag == "input" and n.attrs.get("type", "").lower() in INPUT_TYPE_ROLES, "button"),
    (lambda n: n.tag == "iframe" and bool(VIDEO_HOSTS.search(n.attrs.get("src", ""))), "video"),
    (_filled_link, "button"),
]


def node_role(n: RawNode) -> NodeRole:
    for pred, role in NODE_RULES:
        if pred(n):
            return role
    return ARIA_ROLES.get(n.aria_role or "") or TAG_ROLES.get(n.tag) or "group"


# ---- section roles --------------------------------------------------------

QUESTION_RE = re.compile(r"\?\s*$")
PROOF_RE = re.compile(
    r"\b(reviews|testimonials?|ratings?|rated|customers (say|love)|loved by|trusted by|used by|"
    r"powering|what (our|people) (say|are saying)|case stud(y|ies)|join \d[\d,.]*\+?)\b",
    re.I,
)
STARS_RE = re.compile(r"[★⭐]")
QUOTE_START_RE = re.compile(r"^[\"“„«']")
LANDMARK_HEADER = {"header"}
LANDMARK_FOOTER = {"footer"}


@dataclass(frozen=True)
class SectionFacts:
    """What the section-role table looks at, computed once per section."""

    index: int
    count: int
    root_tag: str
    root_aria: str
    roles: dict[str, int]
    tags: frozenset[str]
    heading_texts: tuple[str, ...]
    button_texts: tuple[str, ...]
    texts: tuple[str, ...]
    hero_index: int
    height: float

    def has(self, role: str) -> int:
        return self.roles.get(role, 0)


def _is_header(f: SectionFacts) -> bool:
    if f.index != 0 or "h1" in f.tags:
        return False
    landmark = f.root_tag in LANDMARK_HEADER or f.root_aria == "banner"
    return landmark or f.has("nav") > 0 or (f.height < 200 and f.has("link") >= 2)


def _is_footer(f: SectionFacts) -> bool:
    return f.index == f.count - 1 or f.root_tag in LANDMARK_FOOTER or f.root_aria == "contentinfo"


def _is_faq(f: SectionFacts) -> bool:
    """Question-shaped headings or accordion toggles. A details/summary
    accordion alone is not enough: product pages use it for specs."""
    questions = [t for t in f.heading_texts + f.button_texts if QUESTION_RE.search(t)]
    accordion = "details" in f.tags or "summary" in f.tags
    named = any(re.search(r"\bFAQs?\b|frequently asked|questions", t, re.I) for t in f.heading_texts)
    return len(questions) >= 2 or named or (accordion and len(questions) >= 1)


def _is_social_proof(f: SectionFacts) -> bool:
    if f.has("testimonial"):
        return True
    if sum(bool(STARS_RE.search(t)) for t in f.texts) >= 1:
        return True
    if sum(bool(QUOTE_START_RE.match(t)) and len(t) > 40 for t in f.texts) >= 2:
        return True
    if any(PROOF_RE.search(t) for t in f.heading_texts):
        return True
    return f.has("logo") >= 4


def _is_cta(f: SectionFacts) -> bool:
    return f.has("button") >= 1 and f.has("heading") >= 1 and sum(f.roles.values()) <= 10


def _is_features(f: SectionFacts) -> bool:
    return f.has("heading") >= 3 or f.has("list_item") >= 3


# First match wins.
SECTION_RULES: list[tuple[Callable[[SectionFacts], bool], SectionRole]] = [
    (_is_header, "header"),
    (_is_footer, "footer"),
    (lambda f: f.index == f.hero_index, "hero"),
    (lambda f: f.has("price") > 0, "pricing"),
    (_is_faq, "faq"),
    (_is_social_proof, "social_proof"),
    (_is_features, "features"),
    (_is_cta, "cta"),
]


def section_role(f: SectionFacts) -> SectionRole:
    return next((role for pred, role in SECTION_RULES if pred(f)), "other")
