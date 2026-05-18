"""CLI entrypoint: `dontforget {auth,check,fire}`."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from . import __version__
from .auth import bootstrap
from .config import load


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dontforget", description="Calendar-driven reminders.")
    p.add_argument("--config", type=Path, default=None, help="Path to config TOML.")
    p.add_argument("--version", action="version", version=f"dont-forget {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth", help="One-time OAuth bootstrap.")
    sub.add_parser("check", help="List today's matching events (no notifications sent).")
    fire = sub.add_parser("fire", help="Send notifications for current slot.")
    fire.add_argument("--force", action="store_true", help="Bypass slot + dedup checks.")
    return p


def _die(msg: str, code: int = 2) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return code


def _run(args) -> int:
    cfg = load(args.config) if args.config else load()

    if args.cmd == "auth":
        bootstrap(cfg.client_secret_path, cfg.token_path)
        return 0

    from .runner import check, fire

    if args.cmd == "check":
        matches = check(cfg)
        if not matches:
            print("No matching events today.")
            return 0
        for m in matches:
            slots = ",".join(str(s) for s in m.reminder.slots)
            print(f"[{m.reminder.name}] {m.title}  →  {m.render()}  (slots: {slots})")
        return 0

    if args.cmd == "fire":
        sent = fire(cfg, force=args.force)
        if not sent:
            print("Nothing to send.")
            return 0
        for body in sent:
            print(f"sent: {body}")
        return 0

    return 1


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _run(args)
    except FileNotFoundError as e:
        return _die(str(e))
    except (ValueError, KeyError, re.error, json.JSONDecodeError) as e:
        return _die(f"config or token problem: {e}")
    except Exception as e:  # network/API/AppleScript failures
        return _die(f"{type(e).__name__}: {e}", code=1)


if __name__ == "__main__":
    raise SystemExit(main())
