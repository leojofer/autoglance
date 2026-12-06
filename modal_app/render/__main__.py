"""uv run python -m modal_app.render <capture dir> --ops ops.json --out <dir> [--network]

<capture dir> holds snapshot.html, tree.json and, if the capture wrote one,
assets.tar. ops.json is a RewriteOutput."""

import argparse
import asyncio
import sys
import time
from pathlib import Path

from modal_app.capture.assets import Bundle
from modal_app.render.driver import InvalidOps, render
from modal_app.schema import PageTree, RewriteOutput


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m modal_app.render")
    ap.add_argument("capture", type=Path)
    ap.add_argument("--ops", type=Path, help="omit to render the page unchanged")
    ap.add_argument("--out", required=True)
    ap.add_argument("--network", action="store_true", help="let the snapshot load remote images and fonts")
    args = ap.parse_args()

    tree = PageTree.model_validate_json((args.capture / "tree.json").read_text())
    ops = RewriteOutput.model_validate_json(args.ops.read_text()).ops if args.ops else []
    start = time.monotonic()
    try:
        snapshot = (args.capture / "snapshot.html").read_text()
        assets = Bundle.load(args.capture)
        asyncio.run(render(snapshot, tree, ops, args.out, assets=assets, network=args.network))
    except InvalidOps as e:
        print(f"invalid ops: {e}", file=sys.stderr)
        sys.exit(2)
    finally:
        print(f"render took {time.monotonic() - start:.1f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
