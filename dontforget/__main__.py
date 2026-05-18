"""CLI entrypoint: `dontforget {auth,check,fire}`."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from . import __version__
from .auth import bootstrap, required_scopes
from .config import load


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dontforget", description="Calendar + email reminders that chase you down.")
    p.add_argument("--config", type=Path, default=None, help="Path to config TOML.")
    p.add_argument("--version", action="version", version=f"dont-forget {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth", help="One-time OAuth bootstrap. Requests scopes based on what's enabled in config.")
    sub.add_parser("check", help="List today's matches (calendar + drafts) without sending anything.")
    fire = sub.add_parser("fire", help="Send notifications + digest for the current slot.")
    fire.add_argument("--force", action="store_true", help="Bypass slot + dedup checks.")
    return p


def _die(msg: str, code: int = 2) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return code


def _print_check(snapshot: dict) -> None:
    cal = snapshot.get("calendar", [])
    if cal:
        print("Calendar matches today:")
        for m in cal:
            slots = ",".join(str(s) for s in m.reminder.slots)
            print(f"  [{m.reminder.name}] {m.title}  →  {m.render()}  (slots: {slots})")
    else:
        print("Calendar: no matching events today.")
    stale = snapshot.get("stale_drafts", [])
    if stale:
        print(f"\nStale drafts ({len(stale)}):")
        for d in stale[:10]:
            print(f"  {d.age_hours}h: {d.subject}  →  {d.to or '(no recipient)'}")
    unreplied = snapshot.get("unreplied", [])
    if unreplied:
        print(f"\nUnreplied sent ({len(unreplied)}):")
        for t in unreplied[:10]:
            print(f"  {t.days_old}d: {t.subject}  →  {t.to or '(no recipient)'}")
    err = snapshot.get("gmail_error")
    if err:
        print(f"\nGmail layer error: {err}", file=sys.stderr)


def _run(args) -> int:
    cfg = load(args.config) if args.config else load()

    if args.cmd == "auth":
        # Digest reads getProfile() if `digest.to` is empty (autodetect), and
        # getProfile() needs gmail.readonly. Cheapest fix: any feature that
        # touches the gmail API pulls in gmail.readonly.
        scopes = required_scopes(
            gmail_read=cfg.gmail.enabled or cfg.digest.enabled or cfg.synthesize.enabled,
            gmail_send=cfg.digest.enabled,
            gmail_compose=cfg.synthesize.enabled and cfg.synthesize.create_drafts,
        )
        bootstrap(cfg.client_secret_path, cfg.token_path, scopes=scopes)
        return 0

    from .runner import check, fire

    if args.cmd == "check":
        _print_check(check(cfg))
        return 0

    if args.cmd == "fire":
        summary = fire(cfg, force=args.force)
        if not any([
            summary["calendar_messages"], summary["gmail_nag_messages"],
            summary["drafts_created"], summary["digest_message_id"],
        ]):
            print("Nothing to send.")
            return 0
        # Counts only, not the bodies. Bodies contain pending email subjects
        # and recipients; don't write them to whatever launchd points stdout at.
        print(f"calendar reminders fired: {len(summary['calendar_messages'])}")
        print(f"gmail nags fired: {len(summary['gmail_nag_messages'])}")
        print(f"drafts created: {len(summary['drafts_created'])}")
        if summary["digest_message_id"]:
            print("digest sent")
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
    except Exception as e:
        return _die(f"{type(e).__name__}: {e}", code=1)


if __name__ == "__main__":
    raise SystemExit(main())
