"""CPU checks of the prompt format against DeepSeek's reference encoder, at the pinned revision.

    python -m spikes.llm.test_encoding     (or pytest spikes/llm/test_encoding.py)

Fetches encoding/encoding.py and inference/image_processor.py from the model repo, then checks
that our EFFORT presets render the way vLLM's deepseek_v41 tokenizer mode passes them, and that
serve.image_tokens matches the reference image planner.
"""

import importlib.util
import sys
import tempfile
import types
import urllib.request
from pathlib import Path

from modal_app.llm.serve import EFFORT, MODEL_ID, MODEL_REVISION, image_tokens

BASE = f"https://huggingface.co/{MODEL_ID}/resolve/{MODEL_REVISION}"
_cache = Path(tempfile.gettempdir()) / f"dsv41-ref-{MODEL_REVISION[:8]}"


def _load(rel: str, name: str):
    _cache.mkdir(exist_ok=True)
    path = _cache / Path(rel).name
    if not path.exists():
        urllib.request.urlretrieve(f"{BASE}/{rel}", path)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _encoding():
    return _load("encoding/encoding.py", "encoding")


def _image_processor():
    # plan_image_grid is pure arithmetic; stub the heavy imports it never touches.
    for mod in ("numpy", "torch", "PIL"):
        sys.modules.setdefault(mod, types.ModuleType(mod))
    pil = sys.modules["PIL"]
    pil.Image = pil.ImageOps = None
    sys.modules["torch"].Tensor = object
    return _load("inference/image_processor.py", "image_processor")


def _render(preset: str, messages):
    kwargs = EFFORT[preset]
    thinking = kwargs.get("thinking", True)
    return _encoding().encode_messages(
        messages,
        thinking_mode="thinking" if thinking else "chat",
        reasoning_effort=kwargs.get("reasoning_effort", "high"),
        return_multi_modal_data=True,
    )


VISITOR = [
    {
        "role": "user",
        "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
            {"type": "text", "text": "You are Dana. React."},
        ],
    }
]


def test_crowd_preset_closes_thinking_and_places_image():
    prompt, media = _render("crowd", VISITOR)
    assert prompt.endswith("<｜Assistant｜></think>"), prompt
    assert "Reasoning Effort" not in prompt
    assert prompt.count("<｜deepseek_image｜>") == 1 and len(media["images"]) == 1
    assert prompt.index("<｜deepseek_image｜>") < prompt.index("You are Dana"), "image must lead for prefix caching"


def test_think_presets_render_numeric_effort():
    for preset, effort in (("crowd_think", 10), ("rewrite", 75)):
        prompt, _ = _render(preset, [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}])
        assert f"Reasoning Effort: {effort} (range 1-100" in prompt, prompt
        assert prompt.endswith("<｜Assistant｜><think>"), prompt


def test_image_tokens_match_reference_planner():
    ip = _image_processor()
    args = types.SimpleNamespace(
        vision_patch_size=14, vision_downsample_ratio=3, vision_max_n_token=1024,
        vision_min_pixels=295936, vision_max_wh_ratio=None,
    )  # fmt: skip  (values from config.json vision_config)
    for w, h in [(1440, 900), (390, 844), (1280, 800), (1440, 1100), (1024, 768)]:
        n_h, n_w, _, _ = ip.plan_image_grid(w, h, args)
        assert ip.num_image_tokens(n_h, n_w) == image_tokens(w, h), (w, h)
    assert image_tokens(1440, 900) == 794


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
