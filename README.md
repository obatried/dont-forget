# dont-forget

**Calendar-driven iMessage + macOS notification reminders. You set a regex; it pings you on days that match.**

You put a recurring event on Google Calendar — say `leland ig` on the days you owe a post — and `dont-forget` pings your phone via iMessage (and your Mac via the notification center) at the times you choose. The calendar event is the source of truth. Skip a week by deleting the event; add a date by creating one.

This exists because Google Calendar dropped SMS reminders in 2019 and the alternatives (Zapier, IFTTT, paid Twilio) are heavy for a single-user reminder.

## How it works

Once an hour, a launchd job runs `dontforget fire`. It:

1. Lists today's events on your calendar.
2. Checks each event title against every `match` regex in your config.
3. For matching events whose reminder slot includes the current hour, sends an iMessage to your phone and a macOS notification.
4. Writes a marker file so each slot fires at most once per day.

Single-user, macOS-only, no server. Your token never leaves the machine.

## Requirements

- macOS (iMessage is the text channel).
- Python 3.10+.
- A Google Cloud project with the Calendar API enabled and a Desktop OAuth client. Setup steps are below.
- iMessage signed in on the Mac. The script needs Automation permission for Messages the first time it runs — macOS will prompt.

## Install

```bash
git clone https://github.com/obatried/dont-forget.git
cd dont-forget
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Set up

1. **OAuth credentials.** In [Google Cloud Console](https://console.cloud.google.com):
   1. Create a new project (or reuse one).
   2. In **APIs & Services → Library**, enable the **Google Calendar API**.
   3. In **APIs & Services → OAuth consent screen**, configure consent. Choose **External**, fill in app name + your email, and on the test-users step add the Google account whose calendar you'll read. (You can leave the app in **Testing** state forever — it just means only the test users you list can authorize it, which is fine for a single-user tool.)
   4. In **APIs & Services → Credentials**, click **Create Credentials → OAuth client ID**, choose **Desktop** as the application type, and download the JSON.
   5. macOS may flag the JSON with a warning the first time it's opened; that's safe to dismiss.

2. **Config.**
   ```bash
   mkdir -p ~/.config/dont-forget
   cp config.example.toml ~/.config/dont-forget/config.toml
   mv ~/Downloads/client_secret_*.json ~/.config/dont-forget/client_secret.json
   ```
   Edit `~/.config/dont-forget/config.toml` — at minimum set your `phone` and define one `[[reminder]]`.

3. **Authorize.**
   ```bash
   dontforget auth
   ```
   A browser opens. Approve calendar.readonly. Token saves to `~/.config/dont-forget/token.json`.

4. **Verify.** On a day that should match:
   ```bash
   dontforget check
   ```
   You should see your matched event(s) and the message that would be sent.

5. **Schedule.** Copy `launchd/com.user.dont-forget.plist.template` to `~/Library/LaunchAgents/com.user.dont-forget.plist`, replace `REPLACE_WITH_PATH_TO_dontforget` with the absolute path to your venv's `dontforget` binary (`which dontforget` while the venv is active), then:
   ```bash
   launchctl load -w ~/Library/LaunchAgents/com.user.dont-forget.plist
   ```
   It now fires at the top of every hour and no-ops on hours outside your slots.

6. **Confirm.** Force-fire once to confirm Messages and notifications both work (this bypasses slot/dedup gates):
   ```bash
   dontforget fire --force
   ```

## Config

See `config.example.toml` for a fully-commented version. A minimal one:

```toml
[notify]
phone = "+15555555555"

[paths]
token = "~/.config/dont-forget/token.json"
client_secret = "~/.config/dont-forget/client_secret.json"
state = "~/.local/state/dont-forget"

[[reminder]]
name = "leland-ig"
match = '^leland\s+ig\b'
message = "post {brand} on {channel}"
slots = [8, 12, 16]
```

`{brand}` is the event title minus its last token. `{channel}` is the last token. So `leland ig` → `post leland on ig`. You can also use `{title}` for the whole title verbatim.

Multiple reminders are fine. Multiple matches per event use the first matching reminder.

## Commands

| Command | What it does |
|---|---|
| `dontforget auth` | One-time OAuth bootstrap. |
| `dontforget check` | Print today's matching events. No notifications sent. |
| `dontforget fire` | Send notifications for any reminder whose slot includes the current hour, deduped per slot per day. |
| `dontforget fire --force` | Bypass slot + dedup checks. For manual testing. |

## Troubleshooting

**iMessage fails with "Not authorized to send Apple events"**: open System Settings → Privacy & Security → Automation, find the binary running the job (your terminal or the venv's `python`), and grant it access to **Messages**.

**OAuth "App not verified" warning**: Google shows this for any Desktop client in Testing state. Click "Advanced → Go to (your app)" — safe because the app is yours.

**Notification doesn't appear**: open System Settings → Notifications → Script Editor and confirm alerts are enabled. macOS shows osascript notifications under that app by default.

**`No matching events today` when you expect a match**: titles are matched case-insensitively against your regex. Test with `python3 -c "import re; print(re.search(r'YOUR_REGEX', 'YOUR EVENT TITLE', re.I))"`. Note that anchored patterns like `^foo` only match if the event title starts with `foo`.

**Token expired**: re-run `dontforget auth`. The refresh token is supposed to last indefinitely but Google sometimes invalidates them after long idle periods or scope changes.

## Why "dont-forget"

Because that's what you'd shout at past-you.

## License

MIT.
