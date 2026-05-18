"""Core: check today's events and fire notifications at active slots."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .calendar_reader import Match, today_matches
from .config import Config
from .notifier import fire as fire_notification


def _marker_path(state_dir: Path, today_iso: str, hour: int, name: str) -> Path:
    return state_dir / f"{today_iso}-{hour:02d}-{name}.txt"


def check(cfg: Config) -> list[Match]:
    """Return today's matches without sending anything."""
    return today_matches(cfg)


def fire(cfg: Config, force: bool = False) -> list[str]:
    """Fire notifications for any matches whose slot includes the current hour.
    Returns the bodies sent (empty list = no-op)."""
    matches = today_matches(cfg)
    if not matches:
        return []

    now = datetime.now().astimezone()
    hour = now.hour
    today_iso = now.date().isoformat()
    cfg.state_dir.mkdir(parents=True, exist_ok=True)

    # Group matches by reminder so we can dedupe + format together
    by_reminder: dict[str, list[Match]] = defaultdict(list)
    for m in matches:
        by_reminder[m.reminder.name].append(m)

    sent: list[str] = []
    for name, group in by_reminder.items():
        reminder = group[0].reminder
        if not force and hour not in reminder.slots:
            continue
        marker = _marker_path(cfg.state_dir, today_iso, hour, name)
        if not force and marker.exists():
            continue
        lines = [m.render() for m in group]
        body = fire_notification(
            phone=cfg.phone,
            lines=lines,
            sound=cfg.sound,
            repeat=cfg.repeat,
        )
        if body:
            marker.write_text(",".join(m.event_id for m in group))
            sent.append(body)
    return sent
