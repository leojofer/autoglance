import pytest
from fastapi.testclient import TestClient

from modal_app.artifacts import artifacts_app


@pytest.mark.parametrize("file", ["snapshot.html", "assets.tar", "events.ndjson"])
def test_capture_files_that_are_not_images_or_json_are_never_served(file):
    r = TestClient(artifacts_app()).get(f"/artifacts/{'a' * 20}/{file}")
    assert r.status_code == 404
