"""Command-line interface: `logmedic diagnose` and `logmedic serve`."""

from __future__ import annotations

import argparse
import json
import sys

from .core import diagnose


def _read_log(path: str | None) -> str:
    if path is None or path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="logmedic",
        description="Diagnose backend incidents from raw logs.")
    sub = parser.add_subparsers(dest="command", required=True)

    diag = sub.add_parser("diagnose", help="Diagnose a log file (or stdin)")
    diag.add_argument("file", nargs="?", default="-",
                      help="Log file path, or - for stdin (default)")
    diag.add_argument("--backend", default="auto",
                      choices=["auto", "demo", "api", "local"],
                      help="Inference backend (default: auto)")
    diag.add_argument("--json", action="store_true", help="Emit JSON")

    serve = sub.add_parser("serve", help="Start the web UI")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--backend", default="auto",
                       choices=["auto", "demo", "api", "local"])

    args = parser.parse_args(argv)

    if args.command == "diagnose":
        log_text = _read_log(args.file)
        if not log_text.strip():
            print("No log input provided.", file=sys.stderr)
            return 2
        result = diagnose(log_text, backend=args.backend)
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False)
              if args.json else result.render())
        return 0

    if args.command == "serve":
        from .web import serve as run_server

        run_server(host=args.host, port=args.port, backend=args.backend)
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
