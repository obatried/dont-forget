"""HTML email digest. Sent to yourself once a day with everything you owe."""
from __future__ import annotations

import html
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from . import gmail_reader
from .calendar_reader import Match
from .gmail_reader import StaleDraft, UnrepliedThread


def _draft_link(draft_id: str) -> str:
    return f"https://mail.google.com/mail/u/0/#drafts/{draft_id}"


def _thread_link(thread_id: str) -> str:
    return f"https://mail.google.com/mail/u/0/#all/{thread_id}"


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    if not rows:
        return "<p>none</p>"
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = []
    for row in rows:
        body.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>")
    return (
        '<table border="1" cellpadding="6" cellspacing="0" '
        'style="border-collapse:collapse;font-family:sans-serif;font-size:14px;">'
        f'<tr style="background:#f0f0f0;">{head}</tr>' + "".join(body) + "</table>"
    )


def build_html(
    *,
    calendar_matches: Sequence[Match],
    stale_drafts: Sequence[StaleDraft],
    unreplied_threads: Sequence[UnrepliedThread],
    drafts_created: Sequence[str],
) -> str:
    cal_rows = [[html.escape(m.title), html.escape(m.render())] for m in calendar_matches]
    draft_rows = [
        [
            html.escape(d.to or "(no recipient)"),
            html.escape(d.subject),
            f"{d.age_hours}h",
            f'<a href="{_draft_link(d.draft_id)}">open</a>',
        ]
        for d in stale_drafts
    ]
    thread_rows = [
        [
            html.escape(t.to or "(no recipient)"),
            html.escape(t.subject),
            f"{t.days_old}d",
            f'<a href="{_thread_link(t.thread_id)}">open</a>',
        ]
        for t in unreplied_threads
    ]
    new_draft_rows = [[f'<a href="{_draft_link(d)}">{html.escape(d)}</a>'] for d in drafts_created]

    parts = [
        f"<h1>Don't forget — {datetime.now().date().isoformat()}</h1>",
    ]
    if cal_rows:
        parts.append("<h2>Calendar reminders today</h2>")
        parts.append(_table(["event title", "message"], cal_rows))
    if draft_rows:
        parts.append("<h2>Stale drafts (you started a reply and never sent it)</h2>")
        parts.append(_table(["to", "subject", "age", "link"], draft_rows))
    if thread_rows:
        parts.append("<h2>You sent something and nobody replied</h2>")
        parts.append(_table(["to", "subject", "age", "link"], thread_rows))
    if new_draft_rows:
        parts.append("<h2>Drafts I wrote for you (review before sending)</h2>")
        parts.append(_table(["draft"], new_draft_rows))
    if not (cal_rows or draft_rows or thread_rows or new_draft_rows):
        parts.append("<p>Nothing to chase you about today. Nice.</p>")
    return "".join(parts)


def send(
    *,
    token_path: Path,
    to: str,
    calendar_matches: Sequence[Match],
    stale_drafts: Sequence[StaleDraft],
    unreplied_threads: Sequence[UnrepliedThread],
    drafts_created: Sequence[str],
) -> str:
    """Returns the gmail message id of the digest. Empty string = no-op."""
    if not any([calendar_matches, stale_drafts, unreplied_threads, drafts_created]):
        return ""
    body_html = build_html(
        calendar_matches=calendar_matches,
        stale_drafts=stale_drafts,
        unreplied_threads=unreplied_threads,
        drafts_created=drafts_created,
    )
    subject_bits = []
    if calendar_matches:
        subject_bits.append(f"{len(calendar_matches)} cal")
    if stale_drafts:
        subject_bits.append(f"{len(stale_drafts)} drafts")
    if unreplied_threads:
        subject_bits.append(f"{len(unreplied_threads)} unreplied")
    subject = f"Don't forget — {' + '.join(subject_bits) or 'daily digest'}"
    return gmail_reader.send_message(token_path, to=to, subject=subject, body_html=body_html)
