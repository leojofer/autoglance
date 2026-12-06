"""Stages 3–4 end to end, locally: infer audience, sample, bios, visit everyone.

    uv run python -m modal_app.crowd.run fixtures/capture/buildingasecondbrain fixtures/crowd/demo --n 100
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modal_app.crowd.llm import CrowdLLM, FakeCrowdLLM
from modal_app.crowd.sample import pick_hero, sample_crowd
from modal_app.crowd.visit import FixationsFor, VisitPage, hero_event, stub_fixations, visit_event, visit_one
from modal_app.schema import AudienceGuess, CrowdHero, CrowdVisit, PageTree, Persona, VisitResult


def build_crowd(tree: PageTree, llm: CrowdLLM, n: int, seed: int) -> tuple[AudienceGuess, list[Persona], Persona]:
    guess = llm.infer_audience(tree)
    personas = sample_crowd(guess, n, seed)
    bios = llm.write_bios(personas)
    personas = [p.model_copy(update={"name": name, "bio": bio}) for p, (name, bio) in zip(personas, bios)]
    return guess, personas, pick_hero(personas)


def run_crowd(
    page: VisitPage, llm: CrowdLLM, fixations_for: FixationsFor, n: int = 100, seed: int = 0
) -> tuple[AudienceGuess, list[Persona], CrowdHero, list[VisitResult], list[CrowdVisit]]:
    guess, personas, hero = build_crowd(page.tree, llm, n, seed)
    results = [visit_one(p, page, llm, fixations_for) for p in personas]
    events = [visit_event(i, p, r) for i, (p, r) in enumerate(zip(personas, results))]
    return guess, personas, hero_event(hero, page, fixations_for), results, events


def write_demo(capture_dir: Path, out: Path, n: int, seed: int, transcripts: int = 5) -> None:
    page = VisitPage.load(capture_dir)
    guess, personas, hero, results, events = run_crowd(page, FakeCrowdLLM(), stub_fixations, n, seed)
    out.mkdir(parents=True, exist_ok=True)
    crowd = {
        "seed": seed,
        "audience": guess.model_dump(),
        "hero_id": hero.persona.id,
        "personas": [p.model_dump() for p in personas],
    }
    (out / "crowd.json").write_text(json.dumps(crowd, ensure_ascii=False, indent=1))
    lines = [hero.model_dump_json()] + [e.model_dump_json() for e in events]
    (out / "events.ndjson").write_text("\n".join(lines) + "\n")
    # One transcript per outcome first, so the frontend sees every ending.
    picked: list[VisitResult] = []
    for outcome in ("converted", "left", "bounced"):
        picked += [r for r in results if r.outcome == outcome][:1]
    picked += [r for r in results if r not in picked][: transcripts - len(picked)]
    tdir = out / "transcripts"
    tdir.mkdir(exist_ok=True)
    for old in tdir.glob("*.json"):
        old.unlink()
    for r in picked:
        (tdir / f"{r.persona_id}.json").write_text(r.model_dump_json(indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("capture_dir", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    write_demo(args.capture_dir, args.out, args.n, args.seed)


if __name__ == "__main__":
    main()
