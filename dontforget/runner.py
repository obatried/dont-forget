"""Orchestrates calendar + gmail + LLM + digest layers."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path

from . import digest, gmail_reader, llm
from .calendar_reader import Match, today_matches
from .config import Config
from .gmail_reader import StaleDraft, UnrepliedThread
from .notifier import fire_channels


def _marker_path(state_dir: Path, today_iso: str, hour: int, name: str) -> Path:
    return state_dir / f"{today_iso}-{hour:02d}-{name}.txt"


# --------------------------------------------------------------------------- #
# Read passes                                                                  #
# --------------------------------------------------------------------------- #

def check(cfg: Config) -> dict:
    """Returns a dict snapshot of what dont-forget sees today. Never sends."""
    calendar_matches = today_matches(cfg)
    stale = []
    unreplied = []
    if cfg.gmail.enabled:
        try:
            stale = gmail_reader.stale_drafts(cfg.token_path, cfg.gmail.stale_draft_hours)
            unreplied = gmail_reader.unreplied_sent(
                cfg.token_path,
                days_old_min=cfg.gmail.unreplied_days_min,
                days_old_max=cfg.gmail.unreplied_days_max,
                exclude_substrings=cfg.gmail.exclude_substrings,
            )
        except Exception as e:
            # Surface but don't crash so users can still see calendar matches.
            return {
                "calendar": calendar_matches, "stale_drafts": stale,
                "unreplied": unreplied, "gmail_error": str(e),
            }
    return {"calendar": calendar_matches, "stale_drafts": stale, "unreplied": unreplied}


# --------------------------------------------------------------------------- #
# Fire passes                                                                  #
# --------------------------------------------------------------------------- #

def _fire_calendar(cfg: Config, matches: list[Match], hour: int, today_iso: str, force: bool) -> list[str]:
    if not matches:
        return []
    by_reminder: dict[str, list[Match]] = defaultdict(list)
    for m in matches:
        by_reminder[m.reminder.name].append(m)
    sent: list[str] = []
    for name, group in by_reminder.items():
        reminder = group[0].reminder
        if not force and hour not in reminder.slots:
            continue
        marker = _marker_path(cfg.state_dir, today_iso, hour, f"cal-{name}")
        if not force and marker.exists():
            continue
        body = fire_channels(
            "Don't forget",
            [m.render() for m in group],
            channels=cfg.notify.channels,
            sound=cfg.notify.sound,
            repeat=cfg.notify.repeat,
        )
        if body:
            marker.write_text(",".join(m.event_id for m in group))
            sent.append(body)
    return sent


def _fire_gmail_nag(cfg: Config, drafts: list[StaleDraft], hour: int, today_iso: str, force: bool) -> list[str]:
    if not drafts or not cfg.gmail.nag_slots:
        return []
    if not force and hour not in cfg.gmail.nag_slots:
        return []
    marker = _marker_path(cfg.state_dir, today_iso, hour, "gmail-nag")
    if not force and marker.exists():
        return []
    lines = [f"{d.age_hours}h: {d.subject} → {d.to or '(no recipient)'}" for d in drafts[:5]]
    if len(drafts) > 5:
        lines.append(f"+ {len(drafts) - 5} more.")
    body = fire_channels(
        f"{len(drafts)} stale draft{'s' if len(drafts) != 1 else ''}",
        lines,
        channels=cfg.notify.channels,
        sound=cfg.notify.sound,
        repeat=cfg.notify.repeat,
    )
    if body:
        marker.write_text(",".join(d.draft_id for d in drafts))
    return [body] if body else []


def _maybe_synthesize(
    cfg: Config, unreplied: list[UnrepliedThread], today_iso: str, force: bool
) -> list[str]:
    """For each unreplied thread without an existing draft, ask the LLM to draft a reply
    and create the draft in Gmail. Returns the list of created draft ids."""
    if not cfg.synthesize.enabled or not unreplied:
        return []
    marker = _marker_path(cfg.state_dir, today_iso, 0, "synthesize")
    if not force and marker.exists():
        return []
    try:
        api_key = llm.resolve_api_key(cfg.synthesize.api_key_env)
    except ValueError as e:
        print(f"warn: synthesis disabled — {e}")
        return []

    created: list[str] = []
    existing_draft_threads = {
        # Best-effort: skip threads that already have a draft. We can't cheaply map
        # drafts -> thread_id without per-draft full-message lookup, so we accept
        # that occasionally we'll create a second draft and the user will see both.
    }
    for thread in unreplied[:5]:  # cap per fire to avoid runaway costs
        if thread.thread_id in existing_draft_threads:
            continue
        try:
            context = gmail_reader.thread_summary(cfg.token_path, thread.thread_id)
            drafted = llm.synthesize(
                cfg.synthesize.backend,  # type: ignore[arg-type]
                api_key,
                cfg.synthesize.model,
                context,
            )
            if cfg.synthesize.create_drafts and drafted.body and drafted.subject:
                draft_id = gmail_reader.create_draft(
                    cfg.token_path,
                    to=thread.to,
                    subject=drafted.subject,
                    body=drafted.body,
                    thread_id=thread.thread_id,
                )
                created.append(draft_id)
        except Exception as e:
            print(f"warn: synthesis failed for thread {thread.thread_id}: {e}")
    if created:
        cfg.state_dir.mkdir(parents=True, exist_ok=True)
        marker.write_text(",".join(created))
    return created


def _fire_digest(
    cfg: Config,
    matches: list[Match],
    stale: list[StaleDraft],
    unreplied: list[UnrepliedThread],
    drafts_created: list[str],
    hour: int,
    today_iso: str,
    force: bool,
) -> str:
    if not cfg.digest.enabled:
        return ""
    if not force and hour != cfg.digest.hour:
        return ""
    marker = _marker_path(cfg.state_dir, today_iso, hour, "digest")
    if not force and marker.exists():
        return ""
    to = cfg.digest.to or gmail_reader.my_email(cfg.token_path)
    msg_id = digest.send(
        token_path=cfg.token_path,
        to=to,
        calendar_matches=matches,
        stale_drafts=stale,
        unreplied_threads=unreplied,
        drafts_created=drafts_created,
    )
    if msg_id:
        marker.write_text(msg_id)
    return msg_id


def fire(cfg: Config, force: bool = False) -> dict:
    """Fire all enabled channels for the current slot. Returns a summary dict."""
    now = datetime.now().astimezone()
    hour = now.hour
    today_iso = now.date().isoformat()
    cfg.state_dir.mkdir(parents=True, exist_ok=True)

    matches = today_matches(cfg)
    stale: list[StaleDraft] = []
    unreplied: list[UnrepliedThread] = []
    if cfg.gmail.enabled:
        try:
            stale = gmail_reader.stale_drafts(cfg.token_path, cfg.gmail.stale_draft_hours)
            unreplied = gmail_reader.unreplied_sent(
                cfg.token_path,
                days_old_min=cfg.gmail.unreplied_days_min,
                days_old_max=cfg.gmail.unreplied_days_max,
                exclude_substrings=cfg.gmail.exclude_substrings,
            )
        except Exception as e:
            print(f"warn: gmail layer failed: {e}")

    sent_cal = _fire_calendar(cfg, matches, hour, today_iso, force)
    sent_nag = _fire_gmail_nag(cfg, stale, hour, today_iso, force)
    drafts_created = _maybe_synthesize(cfg, unreplied, today_iso, force)
    digest_id = _fire_digest(cfg, matches, stale, unreplied, drafts_created, hour, today_iso, force)

    return {
        "calendar_messages": sent_cal,
        "gmail_nag_messages": sent_nag,
        "drafts_created": drafts_created,
        "digest_message_id": digest_id,
    }
