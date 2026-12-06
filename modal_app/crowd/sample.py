"""Stratified, seeded sampling of a crowd from an AudienceGuess.

Same guess + seed → the same crowd, byte for byte. Names and bios come later
from the LLM (see llm.py); everything the simulation uses is decided here.
"""

from __future__ import annotations

import math
import random
import zlib

from modal_app.schema import (
    AgeBand,
    AudienceGuess,
    Behaviour,
    Connection,
    IntentStage,
    Knobs,
    Persona,
    PersonaContext,
    Segment,
    Size,
)

DESKTOP = Size(w=1440, h=900)
MOBILE = Size(w=390, h=844)
"""Must match the capture viewports in modal_app/capture/driver.py."""

AGE_BANDS: tuple[AgeBand, ...] = ("18-24", "25-34", "35-44", "45-54", "55-64", "65+")
OLDER: tuple[AgeBand, ...] = ("55-64", "65+")
LOW_PATIENCE_S = 10.0

# Per-country context. Approximate, rounded on purpose:
# - mobile: share of web page views on mobile, StatCounter GlobalStats
#   "Desktop vs Mobile market share", 2024 annual.
# - ages: share of adult internet users per band, from UN World Population
#   Prospects 2024 age structure weighted by ITU/Eurostat internet use by age.
# - connection: slow/average/fast split around Ookla Speedtest Global Index
#   2024 median mobile + fixed speeds.
CONTEXT: dict[str, dict] = {
    "US": {"mobile": 0.48, "ages": (0.12, 0.20, 0.19, 0.16, 0.17, 0.16), "connection": (0.10, 0.35, 0.55)},
    "GB": {"mobile": 0.50, "ages": (0.11, 0.19, 0.18, 0.17, 0.17, 0.18), "connection": (0.10, 0.40, 0.50)},
    "DE": {"mobile": 0.42, "ages": (0.09, 0.17, 0.17, 0.17, 0.21, 0.19), "connection": (0.15, 0.45, 0.40)},
    "IN": {"mobile": 0.78, "ages": (0.25, 0.28, 0.20, 0.13, 0.09, 0.05), "connection": (0.30, 0.45, 0.25)},
    "*": {"mobile": 0.60, "ages": (0.18, 0.24, 0.20, 0.15, 0.13, 0.10), "connection": (0.20, 0.40, 0.40)},
}
CONNECTIONS: tuple[Connection, ...] = ("slow", "average", "fast")

INTENT_MULTIPLIER: dict[IntentStage, float] = {
    "unaware": 0.3, "problem_aware": 0.6, "comparing": 1.0, "ready": 1.8,
}
LEGIBILITY_PENALTY: dict[AgeBand, float] = {
    "18-24": 0.0, "25-34": 0.0, "35-44": 0.0, "45-54": 0.15, "55-64": 0.3, "65+": 0.5,
}
DWELL: dict[str, tuple[float, float]] = {"scanner": (0.6, 1.3), "reader": (1.4, 0.8)}
"""reading style → (text, image) dwell multipliers."""
SECONDS_PER_VIEWPORT = 6.0

AVATARS: dict[AgeBand, tuple[str, ...]] = {
    "18-24": ("🧑", "👩", "👨", "🧑‍🦱", "👱"),
    "25-34": ("🧑", "👩", "👨", "🧔", "👩‍🦰"),
    "35-44": ("🧔", "👩", "👨", "🧑‍🦰", "👱‍♀️"),
    "45-54": ("🧔‍♂️", "👩‍🦳", "👨‍🦳", "🧑‍🦳", "👱‍♂️"),
    "55-64": ("👨‍🦳", "👩‍🦳", "🧓", "👨‍🦲"),
    "65+": ("🧓", "👵", "👴"),
}


def context_table(country: str) -> dict:
    return CONTEXT.get(country.upper(), CONTEXT["*"])


def allocate(segments: list[Segment], n: int) -> list[int]:
    """Largest-remainder allocation of n by weight, at least one per segment."""
    if n < len(segments):
        raise ValueError(f"need at least {len(segments)} personas for {len(segments)} segments")
    total = sum(s.weight for s in segments) or 1.0
    spare = n - len(segments)
    exact = [spare * s.weight / total for s in segments]
    counts = [1 + math.floor(e) for e in exact]
    by_remainder = sorted(range(len(segments)), key=lambda i: (-(exact[i] % 1), i))
    for i in by_remainder[: n - sum(counts)]:
        counts[i] += 1
    return counts


def knobs(behaviour: Behaviour, age_band: AgeBand) -> Knobs:
    """Trait → knob mapping, exactly per ARCHITECTURE.md, Personas step 3."""
    patience = behaviour.patience_s
    text, image = DWELL[behaviour.reading_style]
    needs: list[str] = []
    if behaviour.trust_threshold > 0.6:
        needs.append("testimonials or reviews from people like them")
    if behaviour.trust_threshold > 0.8:
        needs.append("a guarantee or refund policy")
    if behaviour.price_sensitivity > 0.5:
        needs.append("a clear price")
    if behaviour.price_sensitivity > 0.75:
        needs.append("proof it is worth the money")
    return Knobs(
        step_budget=max(1, min(12, round(patience / SECONDS_PER_VIEWPORT))),
        scanpath_len=max(3, min(12, round(3 + patience / 5))),
        dwell_text=text,
        dwell_image=image,
        prior_convert=min(0.95, behaviour.propensity * INTENT_MULTIPLIER[behaviour.intent_stage]),
        needs_to_see=needs,
        legibility_penalty=LEGIBILITY_PENALTY[age_band],
    )


def avatar(age_band: AgeBand, segment: str) -> str:
    choices = AVATARS[age_band]
    return choices[zlib.crc32(segment.encode()) % len(choices)]


def _jitter(rng: random.Random, centre: float, spread: float = 0.1) -> float:
    return round(min(1.0, max(0.0, rng.gauss(centre, spread))), 3)


def _behaviour(rng: random.Random, seg: Segment) -> Behaviour:
    return Behaviour(
        intent_stage=seg.intent_stage,
        patience_s=round(rng.uniform(seg.patience_s.lo, seg.patience_s.hi), 1),
        reading_style="scanner" if rng.random() < seg.scanner_share else "reader",
        familiarity=_jitter(rng, seg.familiarity),
        price_sensitivity=_jitter(rng, seg.price_sensitivity),
        trust_threshold=_jitter(rng, seg.trust_threshold),
        propensity=_jitter(rng, seg.base_propensity, 0.05),
    )


def _quota(rng: random.Random, n: int, share: float) -> set[int]:
    """Exactly round(n * share) indices (at least one), spread at random."""
    k = max(1, min(n, round(n * share)))
    return set(rng.sample(range(n), k))


def sample_crowd(guess: AudienceGuess, n: int = 100, seed: int = 0) -> list[Persona]:
    rng = random.Random(f"crowd:{seed}")
    table = context_table(guess.country)
    counts = allocate(guess.segments, n)
    segments = [seg for seg, c in zip(guess.segments, counts) for _ in range(c)]

    mobile = _quota(rng, n, table["mobile"])
    ages: list[AgeBand] = rng.choices(AGE_BANDS, weights=table["ages"], k=n)
    connections: list[Connection] = rng.choices(CONNECTIONS, weights=table["connection"], k=n)
    behaviours = [_behaviour(rng, seg) for seg in segments]
    seeds = [rng.getrandbits(32) for _ in range(n)]

    # Edge cases are always present, even when the draw missed them.
    if not any(a in OLDER for a in ages):
        ages[rng.randrange(n)] = rng.choice(OLDER)
    if not any(b.patience_s <= LOW_PATIENCE_S for b in behaviours):
        i = min(range(n), key=lambda i: behaviours[i].patience_s)
        behaviours[i] = behaviours[i].model_copy(update={"patience_s": LOW_PATIENCE_S})

    personas = []
    for i in range(n):
        device = "mobile" if i in mobile else "desktop"
        personas.append(
            Persona(
                id=f"p{i:03d}",
                seed=seeds[i],
                segment=segments[i].name,
                context=PersonaContext(
                    age_band=ages[i],
                    device=device,
                    viewport=MOBILE if device == "mobile" else DESKTOP,
                    connection=connections[i],
                ),
                behaviour=behaviours[i],
                knobs=knobs(behaviours[i], ages[i]),
                avatar=avatar(ages[i], segments[i].name),
            )
        )
    return personas


def _vector(p: Persona) -> tuple[float, ...]:
    b = p.behaviour
    return (b.patience_s / 60, b.familiarity, b.price_sensitivity, b.trust_threshold, b.propensity)


def pick_hero(personas: list[Persona]) -> Persona:
    """The persona nearest the centre of the largest segment."""
    sizes: dict[str, int] = {}
    for p in personas:
        sizes[p.segment] = sizes.get(p.segment, 0) + 1
    largest = max(sizes, key=lambda s: (sizes[s], s))
    members = [p for p in personas if p.segment == largest]
    vectors = [_vector(p) for p in members]
    centre = [sum(col) / len(vectors) for col in zip(*vectors)]
    return min(members, key=lambda p: (math.dist(_vector(p), centre), p.id))
