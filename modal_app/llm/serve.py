"""DeepSeek V4.1 Flash (1017) on Modal: weights in a Volume, vLLM behind @modal.web_server.

    modal run modal_app/llm/serve.py::download_weights   # one-off, CPU only, ~510 GB
    modal deploy modal_app/llm/serve.py                    # serving (B200:2, scale to zero)
    AUTOGLANCE_LLM_MIN_CONTAINERS=1 modal deploy modal_app/llm/serve.py   # keep one warm (~$18/h)

The pipeline finds it by name (modal_app/llm/client.py). A cold start takes 11 to 33
minutes (spikes/llm/results_run*.json), longer than a job may run, so keep one container
warm while people use autoglance.

The serve flags are vLLM 0.34.0's own recipe for this model on B200, single-node TP2
(recipes/models/deepseek-ai/DeepSeek-V4.1-Flash.yaml): Engram tables (183 GiB) in pinned
host RAM, FlashInfer sparse MLA, FP8 KV cache, DSpark speculative decoding.
"""

import math
import os
import subprocess
import threading
import time

import modal

from modal_app.llm.presets import EFFORT, SERVED_NAME  # noqa: F401  (EFFORT: re-exported for the spikes)

MINUTES = 60
GIB = 1024  # MiB

MODEL_ID = "deepseek-ai/DeepSeek-V4.1-Flash-1017"
MODEL_REVISION = "08c8657f02291e11b6f6b63e0e16014f8e748518"
WEIGHTS_DIR = "/weights"
MODEL_DIR = f"{WEIGHTS_DIR}/{MODEL_ID}"
PORT = 8000

GPU = "B200:2"
TP = 2
MIN_CONTAINERS = int(os.environ.get("AUTOGLANCE_LLM_MIN_CONTAINERS", "0"))
"""Read at deploy time. 1 keeps a container up, so jobs never wait on a cold start."""
# Every container kills itself after this, whatever it is doing. Not when one is
# kept warm: Modal would start its replacement at once, and jobs would wait out
# a cold start every 90 minutes.
MAX_CONTAINER_SECONDS = 90 * MINUTES if MIN_CONTAINERS == 0 else None

app = modal.App("autoglance-llm-spike")

weights = modal.Volume.from_name("autoglance-llm-weights", create_if_missing=True, version=2)
compile_cache = modal.Volume.from_name("autoglance-llm-vllm-cache", create_if_missing=True)

download_image = modal.Image.debian_slim(python_version="3.12").uv_pip_install(
    "huggingface_hub==2.6.0"
).env({"HF_XET_HIGH_PERFORMANCE": "1"})

vllm_image = (
    modal.Image.from_registry(
        "vllm/vllm-openai:v0.34.0@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1"
    )
    .entrypoint([])
    # The image's Python comes from uv; Modal looks for a `python` on PATH.
    .run_commands("ln -sf \"$(command -v python3)\" /usr/local/bin/python && python --version")
    .env(
        {
            "VLLM_ENGINE_READY_TIMEOUT_S": "3600",
            "VLLM_CACHE_ROOT": "/vllm-cache",
            "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
            # So the container reads the same MIN_CONTAINERS the deploy did.
            "AUTOGLANCE_LLM_MIN_CONTAINERS": str(MIN_CONTAINERS),
        }
    )
    .add_local_python_source("modal_app")
)


def serve_command() -> list[str]:
    return [
        "vllm", "serve", MODEL_DIR,
        "--served-model-name", SERVED_NAME,
        "--host", "0.0.0.0",
        "--port", str(PORT),
        "--tokenizer-mode", "deepseek_v41",
        "--tensor-parallel-size", str(TP),
        "--engram-config", '{"cpu_offload":true}',
        "--attention-config",
        '{"backend":"FLASHINFER_MLA_SPARSE_DSV41","indexer_kv_dtype":"mxfp4","indexer_sparse_logits":true}',
        "--kv-cache-dtype", "fp8",
        "--max-num-seqs", "128",
        "--max-model-len", "262144",
        "--gpu-memory-utilization", "0.92",
        "--reasoning-parser", "deepseek_v41",
        "--speculative-config",
        '{"method":"dspark","num_speculative_tokens":5,"draft_sample_method":"probabilistic",'
        '"rejection_sample_method":"block","enable_adaptive_verification":true}',
        "--enable-prefix-caching",
    ]  # fmt: skip


def image_tokens(width: int, height: int) -> int:
    """LLM tokens one image costs, per inference/image_processor.py in the model repo.

    Patch 14 px, 3x3 aligner downsample, a newline token per row, start and end tokens,
    capped at 1024 (vision_config.max_image_tokens). Images under min_pixels are upscaled.
    """
    patch, down, cap, min_pixels = 14, 3, 1024, 295936
    if width * height < min_pixels:
        ratio = (min_pixels / (width * height)) ** 0.5
        width, height = int(width * ratio), int(height * ratio)
    cols = math.ceil(math.ceil(width / patch) / down)
    rows = math.ceil(math.ceil(height / patch) / down)
    n = rows * (cols + 1) + 2
    if n > cap:
        raise ValueError(f"{width}x{height} exceeds the image token cap; the processor would shrink it")
    return n


@app.function(image=download_image, volumes={WEIGHTS_DIR: weights}, cpu=16, memory=16 * GIB, timeout=6 * 60 * MINUTES)
def download_weights():
    from huggingface_hub import snapshot_download

    started = time.monotonic()
    snapshot_download(MODEL_ID, revision=MODEL_REVISION, local_dir=MODEL_DIR, max_workers=32)
    weights.commit()
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(MODEL_DIR) for f in fs)
    print(f"downloaded {size / 1e9:.1f} GB in {time.monotonic() - started:.0f}s")


def _self_destruct(seconds: int):
    def kill():
        time.sleep(seconds)
        print(f"container reached its {seconds}s lifetime cap, exiting")
        os._exit(1)

    threading.Thread(target=kill, daemon=True).start()


@app.cls(
    image=vllm_image,
    gpu=GPU,
    cpu=16,
    memory=320 * GIB,  # Engram tables (183 GiB) live in pinned host RAM
    volumes={WEIGHTS_DIR: weights, "/vllm-cache": compile_cache},
    timeout=60 * MINUTES,
    scaledown_window=5 * MINUTES,
    min_containers=MIN_CONTAINERS,
    max_containers=1,
)
@modal.concurrent(max_inputs=256, target_inputs=128)
class Server:
    @modal.enter()
    def start(self):
        if MAX_CONTAINER_SECONDS:
            _self_destruct(MAX_CONTAINER_SECONDS)
        self.t0 = time.time()
        print(f"[timing] container_enter {self.t0:.1f}")
        self.proc = subprocess.Popen(serve_command())

    @modal.web_server(port=PORT, startup_timeout=60 * MINUTES)
    def serve(self):
        pass

    @modal.exit()
    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=60)
