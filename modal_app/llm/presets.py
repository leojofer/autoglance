"""What the server (serve.py) and its clients (client.py) agree on. No imports,
so both the vLLM image and the web image can load it."""

DEFAULT_CLS = "autoglance-llm-spike:Server"
"""`<app>:<Cls>` of the deployed server in modal_app/llm/serve.py."""

SERVED_NAME = "deepseek-v4.1-flash"

# Request presets. vLLM's deepseek_v41 tokenizer mode reads these from chat_template_kwargs
# (vllm/tokenizers/deepseek_v41.py): thinking defaults to on, effort to "high" (75).
EFFORT = {
    "crowd": {"thinking": False},
    "crowd_think": {"thinking": True, "reasoning_effort": 10},
    "rewrite": {"thinking": True, "reasoning_effort": 75},
}
