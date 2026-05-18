"""Config loader. Reads a TOML file and returns typed dataclasses."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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
class GmailSettings:
    enabled: bool = False
    stale_draft_hours: float = 24.0
    nag_slots: tuple[int, ...] = ()
    unreplied_days_min: int = 5
    unreplied_days_max: int = 14
    exclude_substrings: tuple[str, ...] = ()


@dataclass(frozen=True)
class DigestSettings:
    enabled: bool = False
    hour: int = 8
    to: str = ""  # empty -> autodetect from profile


@dataclass(frozen=True)
class SynthesizeSettings:
    enabled: bool = False
    backend: str = "openai"  # "openai" | "anthropic"
    model: str = "gpt-4o-mini"
    api_key_env: str = "OPENAI_API_KEY"
    create_drafts: bool = True  # if False, synthesis runs but discards output. Useful for dry-run cost testing.


@dataclass(frozen=True)
class NotifySettings:
    sound: str = "Glass"
    repeat: bool = False
    channels: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Config:
    calendar_id: str
    notify: NotifySettings
    gmail: GmailSettings
    digest: DigestSettings
    synthesize: SynthesizeSettings
    token_path: Path
    client_secret_path: Path
    state_dir: Path
    reminders: tuple[Reminder, ...]


def _expand(p: str) -> Path:
    return Path(os.path.expanduser(p)).resolve()


def _build_channels(notify: dict[str, Any]) -> dict[str, Any]:
    channels: dict[str, Any] = {}
    # [notify.macos] table presence (even empty) = enabled.
    if "macos" in notify and isinstance(notify["macos"], dict):
        channels["macos"] = {}
    imessage = notify.get("imessage")
    if isinstance(imessage, dict) and imessage.get("phone"):
        channels["imessage"] = {"phone": imessage["phone"]}
    telegram = notify.get("telegram")
    if isinstance(telegram, dict) and telegram.get("bot_token") and telegram.get("chat_id"):
        channels["telegram"] = {"bot_token": telegram["bot_token"], "chat_id": telegram["chat_id"]}
    pushover = notify.get("pushover")
    if isinstance(pushover, dict) and pushover.get("user_key") and pushover.get("app_token"):
        channels["pushover"] = {"user_key": pushover["user_key"], "app_token": pushover["app_token"]}
    webhook = notify.get("webhook")
    if isinstance(webhook, dict) and webhook.get("url"):
        channels["webhook"] = {"url": webhook["url"]}
    return channels


def load(path: Path | None = None) -> Config:
    cfg_path = path or DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        raise FileNotFoundError(
            f"Config not found at {cfg_path}. Copy config.example.toml and edit it."
        )
    with cfg_path.open("rb") as f:
        raw = tomllib.load(f)

    cal = raw.get("calendar", {})
    notify_raw = raw.get("notify", {})
    paths = raw.get("paths", {})
    reminders_raw = raw.get("reminder", [])
    if isinstance(reminders_raw, dict):
        reminders_raw = [reminders_raw]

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

    channels = _build_channels(notify_raw)
    notify_cfg = NotifySettings(
        sound=str(notify_raw.get("sound", "Glass")),
        repeat=bool(notify_raw.get("repeat", False)),
        channels=channels,
    )

    gmail_raw = raw.get("gmail", {})
    gmail_cfg = GmailSettings(
        enabled=bool(gmail_raw.get("enabled", False)),
        stale_draft_hours=float(gmail_raw.get("stale_draft_hours", 24)),
        nag_slots=tuple(int(s) for s in gmail_raw.get("nag_slots", [])),
        unreplied_days_min=int(gmail_raw.get("unreplied_days_min", 5)),
        unreplied_days_max=int(gmail_raw.get("unreplied_days_max", 14)),
        exclude_substrings=tuple(str(s) for s in gmail_raw.get("exclude_substrings", [])),
    )

    digest_raw = raw.get("digest", {})
    digest_cfg = DigestSettings(
        enabled=bool(digest_raw.get("enabled", False)),
        hour=int(digest_raw.get("hour", 8)),
        to=str(digest_raw.get("to", "")),
    )
    if not 0 <= digest_cfg.hour <= 23:
        raise ValueError(f"digest.hour {digest_cfg.hour} out of range 0-23")

    syn_raw = raw.get("synthesize", {})
    syn_cfg = SynthesizeSettings(
        enabled=bool(syn_raw.get("enabled", False)),
        backend=str(syn_raw.get("backend", "openai")),
        model=str(syn_raw.get("model", "gpt-4o-mini")),
        api_key_env=str(syn_raw.get("api_key_env", "OPENAI_API_KEY")),
        create_drafts=bool(syn_raw.get("create_drafts", True)),
    )
    if syn_cfg.backend not in {"openai", "anthropic"}:
        raise ValueError(f"synthesize.backend must be 'openai' or 'anthropic', got {syn_cfg.backend!r}")

    return Config(
        calendar_id=cal.get("id", "primary"),
        notify=notify_cfg,
        gmail=gmail_cfg,
        digest=digest_cfg,
        synthesize=syn_cfg,
        token_path=_expand(paths.get("token", "~/.config/dont-forget/token.json")),
        client_secret_path=_expand(
            paths.get("client_secret", "~/.config/dont-forget/client_secret.json")
        ),
        state_dir=_expand(paths.get("state", "~/.local/state/dont-forget")),
        reminders=tuple(reminders),
    )
