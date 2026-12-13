"""CLI server launcher for the SongGen Web UI (localhost-only by default)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

import uvicorn

from songgen.web.app import create_app


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="songgen-web",
        description="Launch the local SongGen Studio Web UI.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host (defaults to 127.0.0.1 for local-only access).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="TCP port to listen on (1024-65535). Default: 8000.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 1 <= args.port <= 65535:
        raise SystemExit(f"Invalid port: {args.port}")

    app = create_app()
    print(f"SongGen Web UI running at http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
