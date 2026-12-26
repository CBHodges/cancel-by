"""Core CLI: `serve` (web app), `check-config` (live settings + demo self-check), `hash-password`."""

import argparse
import getpass
import os
import sys

from .web.auth import hash_password


def _check(_args):
    from . import settings as settings_module  # noqa: PLC0415
    from .startup import demo_selfcheck, live_config_problems  # noqa: PLC0415
    problems = live_config_problems()
    for problem in problems:
        sys.stderr.write(f"config: {problem}\n")
    ok, detail = demo_selfcheck(settings_module.from_env().fixtures_dir)
    sys.stderr.write(f"selfcheck: {detail}\n")
    return 0 if ok and not problems else 3


def _serve(args):
    import uvicorn  # noqa: PLC0415 - only needed when serving

    from .startup import live_config_problems  # noqa: PLC0415
    from .web.app import create_app  # noqa: PLC0415
    problems = live_config_problems()
    if problems:
        for problem in problems:
            sys.stderr.write(f"refusing to start in live mode: {problem}\n")
        return 3
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="info", proxy_headers=False)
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
    serve.add_argument("--host", default=os.environ.get("CANCELBY_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("CANCELBY_PORT", "8000")))
    sub.add_parser("check-config", help="verify live settings and run the walking-skeleton self-check")
    sub.add_parser("hash-password", help="print CANCELBY_OWNER_PASSWORD_HASH for a password read from stdin")
    args = parser.parse_args(argv)
    return {"serve": _serve, "check-config": _check, "hash-password": _hash}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
