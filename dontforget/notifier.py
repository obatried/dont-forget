"""macOS notification + iMessage channels via osascript."""
from __future__ import annotations

import subprocess
import time
from collections.abc import Iterable


def _osa_quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _run(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def macos_notify(title: str, body: str, sound: str = "Glass") -> None:
    if not body:
        return
    script = (
        f"display notification {_osa_quote(body)} "
        f"with title {_osa_quote(title)} "
        f"sound name {_osa_quote(sound)}"
    )
    result = _run(["osascript", "-e", script], timeout=15)
    if result.returncode != 0:
        raise RuntimeError(f"macOS notification failed: {result.stderr.strip()}")


def imessage(phone: str, body: str) -> None:
    if not body:
        return
    escaped = body.replace("\\", "\\\\").replace('"', '\\"')
    script = (
        'tell application "Messages"\n'
        f'  set targetBuddy to "{phone}"\n'
        '  set targetService to id of 1st service whose service type = iMessage\n'
        '  set theBuddy to buddy targetBuddy of service id targetService\n'
        f'  send "{escaped}" to theBuddy\n'
        'end tell'
    )
    result = _run(["osascript", "-e", script], timeout=30)
    if result.returncode != 0:
        raise RuntimeError(f"iMessage failed: {result.stderr.strip()}")


def fire(phone: str, lines: Iterable[str], sound: str = "Glass", repeat: bool = False) -> str:
    body = "\n".join(line for line in lines if line)
    if not body:
        return ""
    macos_notify("Don't forget", body, sound=sound)
    imessage(phone, body)
    if repeat:
        try:
            time.sleep(30)
            imessage(phone, body)
        except Exception:
            pass
    return body
