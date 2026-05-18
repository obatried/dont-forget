"""Query today's events from Google Calendar and match against reminder patterns."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from googleapiclient.discovery import build

from .auth import load_credentials
from .config import Config, Reminder


@dataclass(frozen=True)
class Match:
    reminder: Reminder
    event_id: str
    title: str

    @property
    def channel(self) -> str:
        parts = self.title.strip().split()
        return parts[-1] if len(parts) >= 2 else ""

    @property
    def brand(self) -> str:
        parts = self.title.strip().split()
        return " ".join(parts[:-1]) if len(parts) >= 2 else self.title.strip()

    def render(self) -> str:
        return self.reminder.message_template.format(
            brand=self.brand, channel=self.channel, title=self.title
        )


def _service(token_path: Path):
    creds = load_credentials(token_path)
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def today_matches(cfg: Config, today: date | None = None) -> list[Match]:
    local_tz = datetime.now().astimezone().tzinfo
    today = today or datetime.now(local_tz).date()
    time_min = datetime.combine(today, time.min, tzinfo=local_tz).isoformat()
    time_max = datetime.combine(today, time.max, tzinfo=local_tz).isoformat()
    svc = _service(cfg.token_path)
    resp = svc.events().list(
        calendarId=cfg.calendar_id,
        timeMin=time_min,
        timeMax=time_max,
        singleEvents=True,
        orderBy="startTime",
        maxResults=250,
    ).execute()
    out: list[Match] = []
    for ev in resp.get("items", []):
        title = (ev.get("summary") or "").strip()
        if not title:
            continue
        for rem in cfg.reminders:
            if rem.pattern.search(title):
                out.append(Match(
                    reminder=rem,
                    event_id=ev.get("id", ""),
                    title=title,
                ))
                break
    return out
