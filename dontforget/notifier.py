"""Pluggable notification channels. Each function fires one channel; runner
calls whichever are enabled in config. No channel is required — if you turn
them all off, dont-forget silently no-ops."""
from __future__ import annotations

import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable
from typing import Any


# --------------------------------------------------------------------------- #
# macOS native: iMessage + Notification Center                                 #
# --------------------------------------------------------------------------- #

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


# --------------------------------------------------------------------------- #
# Cross-platform: Telegram, Pushover, generic webhook                          #
# --------------------------------------------------------------------------- #

def telegram(bot_token: str, chat_id: str, body: str) -> None:
    if not body:
        return
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = json.dumps({"chat_id": chat_id, "text": body}).encode()
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if not data.get("ok"):
                raise RuntimeError(f"telegram error: {data}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"telegram HTTP {e.code}: {e.read().decode('utf-8', errors='ignore')}")


def pushover(user_key: str, app_token: str, title: str, body: str) -> None:
    if not body:
        return
    url = "https://api.pushover.net/1/messages.json"
    data = urllib.parse.urlencode({
        "token": app_token, "user": user_key, "title": title, "message": body,
    }).encode()
    try:
        with urllib.request.urlopen(url, data=data, timeout=15) as resp:
            blob = json.loads(resp.read().decode("utf-8"))
            if blob.get("status") != 1:
                raise RuntimeError(f"pushover error: {blob}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"pushover HTTP {e.code}: {e.read().decode('utf-8', errors='ignore')}")


def webhook(url: str, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()  # drain
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"webhook HTTP {e.code}")


# --------------------------------------------------------------------------- #
# Channel dispatcher                                                           #
# --------------------------------------------------------------------------- #

def fire_channels(
    title: str,
    lines: Iterable[str],
    *,
    channels: dict[str, Any],
    sound: str = "Glass",
    repeat: bool = False,
) -> str:
    """Fire every enabled channel. `channels` maps channel name -> options dict.
    Supported names: imessage, macos, telegram, pushover, webhook.

    Returns the message body that was sent, or empty string if nothing fired."""
    body = "\n".join(line for line in lines if line)
    if not body:
        return ""
    if not channels:
        return ""

    errors: list[str] = []

    def _try(name: str, fn) -> None:
        try:
            fn()
        except Exception as e:
            errors.append(f"{name}: {e}")

    if "macos" in channels:
        _try("macos", lambda: macos_notify(title, body, sound=sound))

    if "imessage" in channels:
        phone = channels["imessage"]["phone"]
        _try("imessage", lambda: imessage(phone, body))
        if repeat:
            try:
                time.sleep(30)
                imessage(phone, body)
            except Exception as e:
                errors.append(f"imessage repeat: {e}")

    if "telegram" in channels:
        opts = channels["telegram"]
        _try("telegram", lambda: telegram(opts["bot_token"], opts["chat_id"], f"{title}\n{body}"))

    if "pushover" in channels:
        opts = channels["pushover"]
        _try("pushover", lambda: pushover(opts["user_key"], opts["app_token"], title, body))

    if "webhook" in channels:
        opts = channels["webhook"]
        _try("webhook", lambda: webhook(opts["url"], {"title": title, "body": body}))

    if errors and len(errors) == len([c for c in channels if c in {"macos", "imessage", "telegram", "pushover", "webhook"}]):
        # All channels failed.
        raise RuntimeError("all channels failed: " + "; ".join(errors))
    return body


# Backwards-compatible thin shim used by older callers.
def fire(phone: str | None, lines: Iterable[str], sound: str = "Glass", repeat: bool = False) -> str:
    channels: dict[str, Any] = {"macos": {}}
    if phone:
        channels["imessage"] = {"phone": phone}
    return fire_channels("Don't forget", lines, channels=channels, sound=sound, repeat=repeat)
