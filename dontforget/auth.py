"""Google OAuth bootstrap. One-time `dontforget auth` opens a browser, asks for
calendar.readonly, saves a token file the daemon can use forever."""
from __future__ import annotations

import json
from datetime import timezone
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow


CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
GMAIL_READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
GMAIL_COMPOSE_SCOPE = "https://www.googleapis.com/auth/gmail.compose"

SCOPES = [CALENDAR_SCOPE]


def required_scopes(*, gmail_read: bool = False, gmail_send: bool = False, gmail_compose: bool = False) -> list[str]:
    scopes = [CALENDAR_SCOPE]
    if gmail_read:
        scopes.append(GMAIL_READ_SCOPE)
    if gmail_send:
        scopes.append(GMAIL_SEND_SCOPE)
    if gmail_compose:
        scopes.append(GMAIL_COMPOSE_SCOPE)
    return scopes


def _persist(creds: Credentials, token_path: Path) -> None:
    token_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "access_token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": creds.scopes,
        "expiry": creds.expiry.replace(tzinfo=timezone.utc).isoformat() if creds.expiry else None,
    }
    token_path.write_text(json.dumps(payload, indent=2))
    token_path.chmod(0o600)


def bootstrap(client_secret_path: Path, token_path: Path, scopes: list[str] | None = None) -> None:
    if not client_secret_path.exists():
        raise FileNotFoundError(
            f"OAuth client secret not found at {client_secret_path}. "
            "Download an OAuth 2.0 Desktop client JSON from Google Cloud Console and save it there."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret_path), scopes or SCOPES)
    creds = flow.run_local_server(port=0)
    _persist(creds, token_path)
    print(f"Saved token to {token_path}")


def load_credentials(token_path: Path) -> Credentials:
    if not token_path.exists():
        raise FileNotFoundError(
            f"Token not found at {token_path}. Run `dontforget auth` first."
        )
    try:
        data = json.loads(token_path.read_text())
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Token file at {token_path} is not valid JSON ({e}). Delete it and run `dontforget auth` again."
        ) from e
    required = ("refresh_token", "token_uri", "client_id", "client_secret")
    missing = [k for k in required if k not in data]
    if missing:
        raise ValueError(
            f"Token file at {token_path} is missing required fields {missing}. "
            "Delete it and run `dontforget auth` again."
        )
    creds = Credentials(
        token=data.get("access_token"),
        refresh_token=data["refresh_token"],
        token_uri=data["token_uri"],
        client_id=data["client_id"],
        client_secret=data["client_secret"],
        scopes=data.get("scopes", SCOPES),
    )
    if not creds.valid:
        creds.refresh(Request())
        _persist(creds, token_path)
    return creds
