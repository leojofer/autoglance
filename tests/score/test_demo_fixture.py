"""The committed frontend fixtures must stay valid and current."""

import json
from pathlib import Path

from modal_app.schema import AttentionMap, CrowdMerged, Fixation, Results

DEMO = Path(__file__).parents[2] / "fixtures/score/demo"


def test_demo_fixtures_validate():
    AttentionMap.model_validate_json((DEMO / "attention.map.json").read_text())
    merged = CrowdMerged.model_validate_json((DEMO / "crowd.merged.json").read_text())
    assert 1 <= len(merged.friction) <= 6
    for name in ("results.json", "results.priced.json"):
        Results.model_validate_json((DEMO / name).read_text())
    visits = [json.loads(line) for line in (DEMO / "crowd.visit.ndjson").read_text().splitlines()]
    assert [v["i"] for v in visits] == list(range(100))
    for v in visits:
        assert v["t"] == "crowd.visit" and v["outcome"] in ("converted", "left", "bounced")
        [Fixation.model_validate(f) for f in v["fixations"]]
