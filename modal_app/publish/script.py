"""Assemble one site's embed script: embed.js with the site config and render/apply.js inlined."""

from __future__ import annotations

import json
from pathlib import Path

from modal_app.publish.patch import Site

HERE = Path(__file__).parent
EMBED_JS = (HERE / "embed.js").read_text()
APPLY_JS = (HERE.parent / "render" / "apply.js").read_text()


def _js_literal(value: object) -> str:
    """JSON that is also safe pasted inline into a <script> element."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return (
        text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
        .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    )


def embed_script(site: Site) -> str:
    return (
        EMBED_JS.replace("/*__SITE__*/", _js_literal(site.model_dump(mode="json")), 1)
        .replace("/*__APPLY__*/", APPLY_JS.strip().rstrip(";"), 1)
    )
