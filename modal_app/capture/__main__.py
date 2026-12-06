"""uv run python -m modal_app.capture <url> --out <dir>"""

import argparse
import asyncio
import sys
import time

from modal_app.capture.driver import CaptureFailed, capture
from modal_app.schema import Envelope


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m modal_app.capture")
    ap.add_argument("url")
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-host", action="append", default=[], help="exempt a host from the SSRF guard")
    args = ap.parse_args()

    def emit(env: Envelope) -> None:
        print(env.model_dump_json(), flush=True)

    start = time.monotonic()
    try:
        asyncio.run(capture(args.url, args.out, emit, allow_hosts=args.allow_host))
    except CaptureFailed:
        sys.exit(1)
    finally:
        print(f"capture took {time.monotonic() - start:.1f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
