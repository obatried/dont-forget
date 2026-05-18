"""Config loader. Reads a TOML file and returns typed dataclasses."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib


DEFAULT_CONFIG_PATH = Path("~/.config/dont-forget/config.toml").expanduser()


@dataclass(frozen=True)
class Reminder:
    name: str
    pattern: re.Pattern
    message_template: str
    slots: tuple[int, ...]


@dataclass(frozen=True)
class Config:
    calendar_id: str
    phone: str
    sound: str
    repeat: bool
    token_path: Path
    client_secret_path: Path
    state_dir: Path
    reminders: tuple[Reminder, ...]


def _expand(p: str) -> Path:
    return Path(os.path.expanduser(p)).resolve()


def load(path: Path | None = None) -> Config:
    cfg_path = path or DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        raise FileNotFoundError(
            f"Config not found at {cfg_path}. Copy config.example.toml and edit it."
        )
    with cfg_path.open("rb") as f:
        raw = tomllib.load(f)

    cal = raw.get("calendar", {})
    notify = raw.get("notify", {})
    paths = raw.get("paths", {})
    reminders_raw = raw.get("reminder", [])
    if isinstance(reminders_raw, dict):  # single [reminder] table
        reminders_raw = [reminders_raw]

    if not reminders_raw:
        raise ValueError("Config must define at least one [[reminder]] block.")

    phone = notify.get("phone")
    if not phone:
        raise ValueError("notify.phone is required.")

    reminders: list[Reminder] = []
    for r in reminders_raw:
        try:
            name = r["name"]
            match = r["match"]
            message = r["message"]
            slots = tuple(int(s) for s in r["slots"])
        except KeyError as e:
            raise ValueError(f"Reminder missing required field: {e}") from e
        for s in slots:
            if not 0 <= s <= 23:
                raise ValueError(f"slot {s} in reminder '{name}' is out of range 0-23.")
        reminders.append(Reminder(
            name=name,
            pattern=re.compile(match, re.I),
            message_template=message,
            slots=slots,
        ))

    return Config(
        calendar_id=cal.get("id", "primary"),
        phone=str(phone),
        sound=str(notify.get("sound", "Glass")),
        repeat=bool(notify.get("repeat", False)),
        token_path=_expand(paths.get("token", "~/.config/dont-forget/token.json")),
        client_secret_path=_expand(
            paths.get("client_secret", "~/.config/dont-forget/client_secret.json")
        ),
        state_dir=_expand(paths.get("state", "~/.local/state/dont-forget")),
        reminders=tuple(reminders),
    )
