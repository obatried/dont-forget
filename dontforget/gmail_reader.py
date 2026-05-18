"""Gmail integration: list stale drafts + unreplied sent threads."""
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path

from googleapiclient.discovery import build

from .auth import load_credentials


@dataclass(frozen=True)
class StaleDraft:
    draft_id: str
    to: str
    subject: str
    age_hours: float


@dataclass(frozen=True)
class UnrepliedThread:
    thread_id: str
    to: str
    subject: str
    days_old: float


def _service(token_path: Path):
    return build("gmail", "v1", credentials=load_credentials(token_path), cache_discovery=False)


def my_email(token_path: Path) -> str:
    svc = _service(token_path)
    return svc.users().getProfile(userId="me").execute()["emailAddress"]


def stale_drafts(token_path: Path, older_than_hours: float) -> list[StaleDraft]:
    # First-page only; Gmail accounts with >100 active drafts get truncated.
    # In practice if you have that many open drafts, dont-forget is the wrong
    # tool — go declare email bankruptcy first.
    svc = _service(token_path)
    resp = svc.users().drafts().list(userId="me", maxResults=100).execute()
    out: list[StaleDraft] = []
    now = datetime.now(tz=timezone.utc)
    for d in resp.get("drafts") or []:
        full = svc.users().drafts().get(userId="me", id=d["id"], format="metadata").execute()
        msg = full.get("message") or {}
        headers = {h["name"].lower(): h["value"] for h in (msg.get("payload", {}).get("headers") or [])}
        internal_ms = int(msg.get("internalDate", "0"))
        if internal_ms == 0:
            continue
        age_h = (now - datetime.fromtimestamp(internal_ms / 1000, tz=timezone.utc)).total_seconds() / 3600
        if age_h < older_than_hours:
            continue
        out.append(StaleDraft(
            draft_id=d["id"],
            to=headers.get("to", ""),
            subject=headers.get("subject", "") or "(no subject)",
            age_hours=round(age_h, 1),
        ))
    return out


def unreplied_sent(
    token_path: Path,
    days_old_min: int,
    days_old_max: int,
    exclude_substrings: tuple[str, ...] = (),
) -> list[UnrepliedThread]:
    """Sent threads where the most recent message in the thread is from you
    (so you sent and they haven't replied). Restricted to a sent-age window."""
    svc = _service(token_path)
    now = datetime.now(tz=timezone.utc)
    after = int(now.timestamp() - days_old_max * 86400)
    before = int(now.timestamp() - days_old_min * 86400)
    q = f"in:sent after:{after} before:{before}"
    resp = svc.users().messages().list(userId="me", q=q, maxResults=100).execute()
    me = svc.users().getProfile(userId="me").execute()["emailAddress"].lower()
    seen: set[str] = set()
    excludes_lower = tuple(s.lower() for s in exclude_substrings)
    out: list[UnrepliedThread] = []
    for stub in resp.get("messages") or []:
        tid = stub.get("threadId")
        if not tid or tid in seen:
            continue
        seen.add(tid)
        thread = svc.users().threads().get(
            userId="me", id=tid, format="metadata",
            metadataHeaders=["From", "To", "Date", "Subject"],
        ).execute()
        msgs = thread.get("messages") or []
        if not msgs:
            continue
        last_sent = None
        last_any_ms = 0
        for m in msgs:
            headers = {h["name"].lower(): h["value"] for h in (m.get("payload", {}).get("headers") or [])}
            frm_email = parseaddr(headers.get("from", ""))[1].lower()
            ts = int(m.get("internalDate", "0"))
            if frm_email == me:
                last_sent = (m, headers, ts)
            if ts > last_any_ms:
                last_any_ms = ts
        if not last_sent:
            continue
        # Skip if a later inbound message exists in the thread.
        if last_any_ms > last_sent[2]:
            continue
        to_field = last_sent[1].get("to", "").lower()
        if any(ex in to_field for ex in excludes_lower):
            continue
        sent_dt = datetime.fromtimestamp(last_sent[2] / 1000, tz=timezone.utc)
        out.append(UnrepliedThread(
            thread_id=tid,
            to=last_sent[1].get("to", ""),
            subject=last_sent[1].get("subject", "") or "(no subject)",
            days_old=round((now - sent_dt).total_seconds() / 86400, 1),
        ))
    return out


def create_draft(
    token_path: Path,
    to: str,
    subject: str,
    body: str,
    thread_id: str | None = None,
    html: bool = False,
) -> str:
    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject
    if html:
        msg.set_content(body, subtype="html")
    else:
        msg.set_content(body)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    payload: dict = {"message": {"raw": raw}}
    if thread_id:
        payload["message"]["threadId"] = thread_id
    draft = _service(token_path).users().drafts().create(userId="me", body=payload).execute()
    return draft["id"]


def send_message(token_path: Path, to: str, subject: str, body_html: str) -> str:
    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body_html, subtype="html")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    sent = _service(token_path).users().messages().send(userId="me", body={"raw": raw}).execute()
    return sent["id"]


def thread_summary(token_path: Path, thread_id: str, max_messages: int = 3, max_body_chars: int = 2000) -> str:
    """Plain-text condensation of the latest messages in a thread for LLM context."""
    svc = _service(token_path)
    thread = svc.users().threads().get(userId="me", id=thread_id, format="full").execute()
    out_parts: list[str] = []
    for m in (thread.get("messages") or [])[-max_messages:]:
        headers = {h["name"].lower(): h["value"] for h in (m.get("payload", {}).get("headers") or [])}
        body = _extract_text(m.get("payload") or {})[:max_body_chars]
        out_parts.append(
            f"From: {headers.get('from','')}\n"
            f"Date: {headers.get('date','')}\n"
            f"Subject: {headers.get('subject','')}\n\n"
            f"{body}\n---"
        )
    return "\n".join(out_parts)


def _extract_text(payload: dict) -> str:
    mime = payload.get("mimeType", "")
    if mime.startswith("text/"):
        data = payload.get("body", {}).get("data")
        if data:
            try:
                return base64.urlsafe_b64decode(data).decode("utf-8", errors="ignore")
            except Exception:
                return ""
    parts = payload.get("parts") or []
    return "\n".join(_extract_text(p) for p in parts).strip()
