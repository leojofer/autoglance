"""The pipeline's eye seam: the stub, and the adapter over modal_app/eyes."""

from pathlib import Path

import numpy as np

from modal_app.crowd.visit import Tile, VisitPage
from modal_app.eyes.model import encode_grid
from modal_app.models import ModalEyes, StubEyes, gaze_from_eyes, look
from modal_app.schema import Box

CAPTURE = Path(__file__).resolve().parents[2] / "fixtures/capture/buildingasecondbrain"
TILE = Tile("desktop", 2, Box(x=0, y=1800, w=1440, h=900), b"jpeg")


def eyes_answer(hot=(300, 1000), paths=((10, 20, 230.0), (700, 400, 180.0))):
    density = np.full((900, 1440), 1e-6, dtype=np.float32)
    y, x = hot
    density[y - 16 : y + 16, x - 16 : x + 16] = 1.0
    return {"grid": encode_grid(density / density.sum()), "paths": [list(paths)]}


def test_the_eyes_grid_becomes_page_px_density_peaking_where_the_model_looked():
    gaze = gaze_from_eyes(eyes_answer(), TILE)
    top = max(gaze.density, key=lambda f: f.duration_ms)
    assert abs(top.x - 1000) <= 32 and abs(top.y - (1800 + 300)) <= 32
    assert all(1800 <= f.y <= 2700 for f in gaze.density)
    assert abs(sum(f.duration_ms for f in gaze.density) - 1) < 0.05


def test_scanpaths_move_from_tile_px_to_page_px():
    gaze = gaze_from_eyes(eyes_answer(), TILE)
    assert [(f.x, f.y, f.duration_ms) for f in gaze.scanpaths[0]] == [(10, 1820, 230), (700, 2200, 180)]


def test_the_real_model_is_called_once_per_device_with_every_tile():
    calls = []

    class Page:
        def remote(self, tiles, n, max_len):
            calls.append((len(tiles), n, max_len))
            return {"tiles": [eyes_answer() for _ in tiles]}

    class Cls:
        page = Page()

    import threading

    eyes = ModalEyes.__new__(ModalEyes)
    eyes._cls = lambda: Cls()
    eyes._busy = threading.Event()
    page = VisitPage.load(CAPTURE)
    seen = look(page, eyes, n=8)
    assert sorted(calls) == [(10, 8, 12), (12, 8, 12)]
    assert len(seen.gaze) == 22


def test_visitors_follow_different_sampled_paths_on_the_same_tile():
    seen = look(VisitPage.load(CAPTURE), StubEyes(), n=8)
    a, b = seen.path(0, "desktop"), seen.path(1, "desktop")
    assert a.keys() == b.keys() and a["desktop:0"] != b["desktop:0"]
    assert all(k.startswith("mobile:") for k in seen.path(0, "mobile"))


def test_a_short_last_tile_is_padded_to_a_viewport_and_gaze_in_the_padding_is_dropped():
    import io

    from PIL import Image

    from modal_app.models import full_viewport

    page = VisitPage.load(CAPTURE)
    last = page.tile("desktop", page.tile_count("desktop", 900) - 1, 900)
    assert last.box.h < 900
    assert Image.open(io.BytesIO(full_viewport(last))).size == (1440, 900)
    gaze = gaze_from_eyes(eyes_answer(hot=(880, 700), paths=((10, 10, 200.0), (10, 880, 200.0))), last)
    assert all(f.y <= last.box.y + last.box.h for f in gaze.density)
    assert [f.y for f in gaze.scanpaths[0]] == [last.box.y + 10]
