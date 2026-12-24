# VT-Class-Seat-Script

Pings your phone when a section you want shows an open seat on VT's public
Timetable of Classes.

**Read this first:** the public timetable is not always right. It showed
ENGE 1216 CRN 15344 as open while Hokie Spa had it full. An alert means
"go check Hokie Spa now", not "a seat is yours". The script never signs in to
Hokie Spa and never touches your registration.

## How it works (the short version)

- **Scraping:** VT has no API (no "door" for programs), so the script does what
  you do in a browser. It fills in the timetable's search form (term, subject,
  course number, "ONLY OPEN Sections"), sends it, and reads the results page.
  Every CRN on that page has a seat open, so if one of yours shows up, it's open.
- **Polling:** asking the same question again and again on a timer ("anything
  open yet?"). Here it's every 30 minutes, which is gentle on VT's server.
- **Cron job:** a schedule rule that runs a program at set times. The line
  `*/30 * * * *` means "every 30 minutes". GitHub Actions can run it on
  GitHub's computers, so your PC can be off.
- **State:** `state.json` remembers which sections were open last time. You only
  get a ping when a section goes from full to open, not on every check.

## Files

| File | What it is |
|---|---|
| `vt_seat_alert.py` | The script |
| `config.json` | The term and the CRNs you're watching. Edit this. |
| `state.json` | What the script saw last run. Leave it alone. |
| `requirements.txt` | Python packages it needs (just `requests`) |
| `.github/workflows/seat-alert.yml` | The GitHub Actions schedule |

## Step 1: set up notifications (ntfy, the default)

[ntfy](https://ntfy.sh) is a free push service. No account needed.

1. Install the **ntfy** app on your phone (App Store or Google Play).
2. Make up a long, random topic name, like `mega-vt-seats-7f3k9q2x`.
   Anyone who knows the name can read or send to it, so don't use a short one.
3. In the app, tap **+** and subscribe to that topic.

Optional extras (set any of these and it sends there too):

- **Discord:** in a server you own, Server Settings > Integrations > Webhooks >
  New Webhook > Copy URL. Use it as `DISCORD_WEBHOOK_URL`.
- **Email (Gmail):** turn on 2-Step Verification on your Google account, then make
  an App Password at myaccount.google.com/apppasswords. Use your address as
  `GMAIL_ADDRESS` and the 16-character app password as `GMAIL_APP_PASSWORD`.
  Optional `ALERT_EMAIL_TO` sends it somewhere else.

## Step 2: try it on your own computer

```bash
cd vt-seat-alert
python -m pip install -r requirements.txt
python vt_seat_alert.py --dry-run
```

`--dry-run` checks the timetable and prints each CRN as open or full, without
sending anything or saving state. If that works, test your phone:

```bash
# macOS / Linux
export NTFY_TOPIC=your-topic-name
python vt_seat_alert.py --test-notify
```

```powershell
# Windows PowerShell
$env:NTFY_TOPIC="your-topic-name"
python vt_seat_alert.py --test-notify
```

You should get a "VT seat alert test" ping.

## Step 3: run it every 30 minutes on GitHub (PC can be off)

The files are already in this repo. On a phone, use github.com in your
browser and tap **Desktop site** if a menu below doesn't show.

1. In the repo: **Settings > Secrets and variables > Actions > New repository secret**.
   Name `NTFY_TOPIC`, value your topic name. (Add the Discord or Gmail ones too
   if you set those up.) Secrets stay hidden, even in a public repo.
2. Go to the **Actions** tab, enable workflows if asked, open **VT seat alert**,
   and press **Run workflow** once. Open the run to see the log, which lists
   each CRN as open or full.

After that it runs on its own every 30 minutes.

**Test ping anytime:** Actions tab > VT seat alert > Run workflow, turn on
"Only send a test notification", then tap the green Run workflow button. Your
phone should get "VT seat alert test" within a minute.

**Why every 30 minutes?** This repo is private. On GitHub's free plan a private
repo gets 2,000 Actions minutes a month, and every run counts as at least
1 minute. Every 30 minutes is about 1,440 runs a month, which fits. Every
15 minutes (about 2,900) would run out. If you make the repo public (free with
no limit) or get GitHub Pro free through the GitHub Student Developer Pack
(3,000 minutes), you can change the cron line in
`.github/workflows/seat-alert.yml` to `*/15 * * * *`.

If a run fails (for example VT's site is down or changed), GitHub emails you
by default.

## Changing what it watches

Edit `config.json`. Each CRN has a label that shows up in the alert:

```json
{
  "term": "202701",
  "campus": "0",
  "courses": [
    { "subject": "ENGE", "number": "1216",
      "crns": { "15355": "ENGE 1216 Tue/Thu 9:30 AM" } },
    { "subject": "MATH", "number": "1225",
      "crns": { "17644": "MATH 1225 MWF 2:30 PM" } }
  ]
}
```

- `term` is the year plus `01` for spring, `06` summer, `09` fall, `12` winter
  (winter uses the year it starts in, so Winter 26-27 is `202612`).
- `campus` `0` is Blacksburg.
- The script makes one request per course, not per CRN, so watching more
  sections of the same course costs nothing extra.

## Stopping it

On GitHub: Actions tab > VT seat alert > the **...** menu > **Disable workflow**.
GitHub also pauses scheduled workflows on public repos after 60 days with no
activity; the state commits usually keep it awake, but check after a quiet stretch.

## Tested

- Read the live public timetable (Spring 2027, ENGE 1216, Dec 23, 2026 at
  7:57 PM ET). With "ONLY OPEN Sections", it listed 15331, 15342, 15343, 15352,
  15353 and 15354. None of the watched CRNs were open, so no alert.
- Ran the script against a local copy of that page layout: it alerted once
  when a section opened, stayed quiet on the next run, reset when it went
  full, alerted again when it reopened, and stopped with a clear error on a
  broken page.
- Not yet run against VT's live server from Python (the test machine couldn't
  reach it). Your first `--dry-run` is that check. If it errors, the form field
  names in `fetch_open_crns()` are the first place to look.
