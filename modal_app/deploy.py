"""uv run modal deploy -m modal_app.deploy"""

from modal_app import artifacts, gateway, pipeline  # noqa: F401  (registers their functions)
from modal_app.app import app

__all__ = ["app"]
