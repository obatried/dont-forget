# dont-forget

**Calendar + email reminders that chase you down.**

You forget things. dont-forget reads your Google Calendar and your Gmail drafts, and pings you on the channels you choose — iMessage, Mac notifications, Telegram, Pushover, a custom webhook — when you owe something. Optionally, an LLM can draft replies for threads you've been sitting on for too long.

Single-user. Local. Your token and credentials never leave your machine. The LLM bits are off by default and opt-in.

## What it actually does

Three independent layers. Mix and match.

1. **Calendar reminders.** Put a recurring event on your calendar called `leland ig` (or whatever) on the days you owe a post. dont-forget pings you at the times you choose. The calendar is the source of truth; delete the event to skip a day.
2. **Stale-draft nag.** Lists Gmail drafts older than N hours and pings you about them. Because "I'll send this in a minute" is a lie.
3. **Unreplied-sent + LLM draft.** Threads where you sent something and they never replied — optionally, an LLM (OpenAI or Anthropic) writes a follow-up draft and saves it to your Drafts folder so you can review and send.

Plus an optional HTML digest emailed to yourself once a day with everything above.

## Notification channels

You can fire any combination on every nag:

- **iMessage** — macOS only
- **macOS Notification Center** — macOS only
- **Telegram** — cross-platform, free, [via bot](https://core.telegram.org/bots#how-do-i-create-a-bot)
- **Pushover** — cross-platform iOS/Android, ~$5 one-time
- **Generic webhook** — POST JSON to your own URL. Wire into Slack, Discord, ntfy, Home Assistant, whatever.

If you turn all of them off, dont-forget silently no-ops. If you only use macOS-native channels, set `[notify.macos]` and `[notify.imessage]` and ignore the rest.

## Requirements

- macOS or Linux. (iMessage requires macOS; everything else is cross-platform.)
- Python 3.10+.
- A Google Cloud project with the Calendar API (and Gmail API, if you enable the email layer) and a Desktop OAuth client. Five to ten minutes to set up; instructions below.

## Install

```bash
git clone https://github.com/obatried/dont-forget.git
cd dont-forget
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Set up

### 1. Google OAuth

In [Google Cloud Console](https://console.cloud.google.com):

1. Create a new project (or reuse one).
2. In **APIs & Services → Library**, enable the **Google Calendar API**. If you'll use the email layer, also enable the **Gmail API**.
3. In **APIs & Services → OAuth consent screen**, choose **External**, fill in app name + your email. On the test-users step add the Google account whose calendar/gmail you'll read. You can leave the app in **Testing** state forever — that just means only your test users can authorize it, which is fine for a single-user tool.
4. In **APIs & Services → Credentials**, click **Create Credentials → OAuth client ID**, choose **Desktop** as the type, and download the JSON.

### 2. Config

```bash
mkdir -p ~/.config/dont-forget
cp config.example.toml ~/.config/dont-forget/config.toml
mv ~/Downloads/client_secret_*.json ~/.config/dont-forget/client_secret.json
```

Edit `~/.config/dont-forget/config.toml`. At a minimum:

- Pick at least one channel under `[notify.*]` and fill in its credentials.
- Define one `[[reminder]]` block.

Optional: turn on `[gmail]`, `[digest]`, and/or `[synthesize]`.

### 3. Authorize

```bash
dontforget auth
```

A browser opens. Approve the scopes (calendar.readonly always, gmail.readonly if you enabled it, gmail.send if you enabled the digest, gmail.compose if you enabled LLM draft creation). Token saves to `~/.config/dont-forget/token.json`.

If you change which features are enabled after first auth, re-run `dontforget auth` to grant the new scopes.

### 4. Verify

```bash
dontforget check
```

Prints today's calendar matches, stale drafts, and unreplied threads. No notifications are sent.

### 5. Schedule

**macOS:** copy `launchd/com.user.dont-forget.plist.template` to `~/Library/LaunchAgents/com.user.dont-forget.plist`, replace `REPLACE_WITH_PATH_TO_dontforget` with the absolute path to your venv's `dontforget` binary (run `which dontforget` while the venv is active), then:

```bash
launchctl load -w ~/Library/LaunchAgents/com.user.dont-forget.plist
```

The launchd entry fires at the top of every hour. dontforget itself decides whether the current hour matches any reminder slot or nag slot — outside the configured slots it no-ops cheaply.

**Linux / non-launchd:** add this to crontab (replace the path):

```cron
0 * * * * /home/you/.venv/bin/dontforget fire
```

### 6. Confirm

Force-fire once to confirm every channel works:

```bash
dontforget fire --force
```

You should see every channel light up.

## CLI

| Command | What it does |
|---|---|
| `dontforget auth` | OAuth bootstrap. Re-run after enabling features that require new scopes. |
| `dontforget check` | Print today's calendar matches + stale drafts + unreplied threads. No side effects. |
| `dontforget fire` | Run the full pipeline for the current slot, deduped per slot per day. |
| `dontforget fire --force` | Bypass slot + dedup checks. For testing. |

## Privacy

- **Calendar + gmail data** stays on your machine and on Google's servers. dont-forget only reads it; nothing is uploaded anywhere else unless you enable LLM synthesis.
- **LLM synthesis** sends thread context (the last few messages of an unreplied thread) to OpenAI or Anthropic, depending on the backend you picked. This is the only data egress in the whole tool. Off by default. Don't turn it on for accounts with sensitive content unless you've read each provider's data-use policy.
- **Telegram, Pushover, webhook**: notification bodies go to those services per their TOS. Don't put secrets in event titles.

## Troubleshooting

**iMessage fails with "Not authorized to send Apple events"**: open System Settings → Privacy & Security → Automation, find the binary running the job (your terminal or the venv's `python`), and grant it access to **Messages**.

**OAuth "App not verified" warning**: Google shows this for any Desktop client in Testing state. Click "Advanced → Go to (your app)" — safe because the app is yours.

**`No matching events today` when you expect a match**: titles are matched case-insensitively against your regex. Test with `python3 -c "import re; print(re.search(r'YOUR_REGEX', 'YOUR EVENT TITLE', re.I))"`. Anchored patterns like `^foo` only match if the event title starts with `foo`.

**Token expired**: re-run `dontforget auth`.

**LLM synthesis fails with "API key empty"**: dont-forget reads the key from the env var named in `synthesize.api_key_env`. Export it in your shell, or add it to your launchd plist as an `EnvironmentVariables` block.

## Why "dont-forget"

Because that's what you'd shout at past-you.

## License

MIT.
