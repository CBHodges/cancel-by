"""Core CLI: `serve` runs the web app with uvicorn; `hash-password` prints a PBKDF2 hash from stdin input."""

import argparse
import getpass
import sys

from .web.auth import hash_password


def _serve(args):
    import uvicorn  # noqa: PLC0415 - only needed when serving

    from .web.app import create_app  # noqa: PLC0415
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="info")
    return 0


def _hash(_args):
    password = getpass.getpass("Owner password: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
    if len(password) < 12:
        sys.stderr.write("Use at least 12 characters.\n")
        return 2
    sys.stdout.write(hash_password(password) + "\n")
    return 0


def main(argv=None):
    """Entry point."""
    parser = argparse.ArgumentParser(prog="cancelby_core")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run the dashboard, API and judge demo")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    sub.add_parser("hash-password", help="print CANCELBY_OWNER_PASSWORD_HASH for a password read from stdin")
    args = parser.parse_args(argv)
    return _serve(args) if args.command == "serve" else _hash(args)


if __name__ == "__main__":
    sys.exit(main())
