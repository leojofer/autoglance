"""Write fixtures/score/demo/ from a synthetic crowd over the real captured tree.

    uv run python -m modal_app.score.demo
"""

import json
from pathlib import Path

from modal_app.schema import AttentionMap, CrowdMerged, PageTree
from modal_app.score.aggregate import aggregate
from modal_app.score.grid import fixation_grid
from modal_app.score.stats import score
from modal_app.score.synthetic import personas, visit

ROOT = Path(__file__).resolve().parents[2]
TREE = ROOT / "fixtures/capture/buildingasecondbrain/tree.json"
OUT = ROOT / "fixtures/score/demo"
SEED = 0
QUALITY_AFTER = 1.6
DEMO_PRICE = 20.0
"""The captured page lists no price; results.priced.json shows the non-null shape."""
OP_IDS = ["op1", "op2", "op3"]


def main() -> None:
    tree = PageTree.model_validate_json(TREE.read_text())
    crowd = personas(seed=SEED)
    before = [visit(tree, p) for p in crowd]
    after = [visit(tree, p, QUALITY_AFTER) for p in crowd]
    agg = aggregate(before, tree)

    # Stand-in for the eye model, which only sees the first viewport.
    fold = [f for v in before for f in v.fixations if f.y < tree.viewport.h]
    OUT.mkdir(parents=True, exist_ok=True)
    _write("attention.map.json", AttentionMap(grid=fixation_grid(fold, tree.page)).model_dump(mode="json"))
    (OUT / "crowd.visit.ndjson").write_text("".join(
        json.dumps({"t": "crowd.visit", "i": i, "avatar": p.avatar, "segment": p.segment.name,
                    "fixations": [f.model_dump() for f in fx], "outcome": v.outcome},
                   ensure_ascii=False) + "\n"
        for i, (p, v, fx) in enumerate(zip(crowd, before, agg.compact))
    ))
    _write("crowd.merged.json", CrowdMerged(grid=agg.grid, friction=agg.friction).model_dump(mode="json"))
    for name, price in (("results.json", None), ("results.priced.json", DEMO_PRICE)):
        r = score(before, after, op_ids=OP_IDS, price_before=price, price_after=price, category="lead_gen")
        _write(name, r.model_dump(mode="json"))
    for f in sorted(OUT.iterdir()):
        print(f"{f.relative_to(ROOT)}  {f.stat().st_size} B")


def _write(name: str, data: dict) -> None:
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
