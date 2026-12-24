#!/usr/bin/env python3
"""
VT open-seat alert.

Checks Virginia Tech's public Timetable of Classes for the sections (CRNs)
listed in config.json and sends a notification when one of them changes
from FULL to OPEN.

How it works, in short:
  1. For each course in config.json, it fills in the timetable's search form
     the same way you would in a browser (term, subject, course number,
     "ONLY OPEN Sections") and sends it with an HTTP POST request.
  2. The results page only lists sections with open seats, so any CRN from
     your list that appears on that page counts as "open".
  3. It compares that with state.json (what it saw last time). Only sections
     that were full before and are open now trigger a notification.
  4. It saves the new state so the next run can compare again.

Important: the public timetable is not always right. It has shown sections as
open while Hokie Spa had them full (for example when seats are held for a
group like General Engineering). Treat an alert as "go check Hokie Spa now",
not "a seat is yours".

Usage:
  python vt_seat_alert.py               normal run (check, notify, save state)
  python vt_seat_alert.py --dry-run     check and print, no notification, no save
  python vt_seat_alert.py --test-notify send one test notification and stop

Notification settings come from environment variables (see README.md):
  NTFY_TOPIC            ntfy.sh topic name (default notification method)
  NTFY_SERVER           optional, defaults to https://ntfy.sh
  DISCORD_WEBHOOK_URL   optional Discord webhook
  GMAIL_ADDRESS + GMAIL_APP_PASSWORD (+ optional ALERT_EMAIL_TO)  optional email
"""

import argparse
import json
import os
import re
import smtplib
import sys
import time
from email.message import EmailMessage
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
CONFIG_PATH = Path(os.environ.get("CONFIG_PATH", HERE / "config.json"))
STATE_PATH = Path(os.environ.get("STATE_PATH", HERE / "state.json"))

# The public timetable's search endpoint (the URL the form submits to).
TIMETABLE_URL = os.environ.get(
    "TIMETABLE_URL", "https://selfservice.banner.vt.edu/ssb/HZSKVTSC.P_ProcRequest"
)
HOKIE_SPA_HINT = "Check Hokie Spa now; the public timetable can be wrong."

# Each CRN on the results page is a link like ...P_ProcComments?CRN=15331&TERM=01...
CRN_LINK_RE = re.compile(r"P_ProcComments\?CRN=(\d{5})&")

HEADERS = {"User-Agent": "vt-seat-alert/1.0 (personal open-seat checker)"}
DELAY_BETWEEN_REQUESTS = 3  # seconds, to be polite to VT's server


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        return default


def fetch_open_crns(term, campus, subject, number):
    """Return the set of CRNs the public timetable lists as open for one course."""
    form = {
        "CAMPUS": campus,
        "TERMYEAR": term,          # e.g. 202701 = Spring 2027 (year + 01)
        "CORE_CODE": "AR%",        # any Pathways/core designation
        "subj_code": subject,
        "SCHDTYPE": "%",           # any schedule type
        "CRSE_NUMBER": number,
        "crn": "",
        "open_only": "on",         # the "ONLY OPEN Sections" option
        "sess_code": "%",          # any modality
        "disp_comments_in": "N",   # skip section comments, smaller page
        "inst_name": "",
        "BTN_PRESSED": "FIND class sections",
    }
    resp = requests.post(TIMETABLE_URL, data=form, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    html = resp.text

    if "NO SECTIONS FOUND" in html.upper():
        return set()  # valid answer: nothing open right now
    if "THERE IS AN ERROR WITH YOUR REQUEST" in html.upper():
        raise RuntimeError(f"VT rejected the search for {subject} {number}. Check config.json.")

    crns = set(CRN_LINK_RE.findall(html))
    if not crns:
        # Neither "no sections" nor any CRN: the page layout probably changed.
        raise RuntimeError(
            f"Could not read results for {subject} {number}. "
            "The timetable page may have changed; the script needs updating."
        )
    return crns


# ---------- notifications ----------

def notify(title, message):
    """Send to every method that has settings. Returns how many succeeded."""
    sent = 0

    topic = os.environ.get("NTFY_TOPIC")
    if topic:
        server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
        r = requests.post(
            f"{server}/{topic}",
            data=message.encode("utf-8"),
            headers={"Title": title, "Priority": "high", "Tags": "rotating_light"},
            timeout=15,
        )
        r.raise_for_status()
        sent += 1

    webhook = os.environ.get("DISCORD_WEBHOOK_URL")
    if webhook:
        r = requests.post(webhook, json={"content": f"**{title}**\n{message}"}, timeout=15)
        r.raise_for_status()
        sent += 1

    gmail = os.environ.get("GMAIL_ADDRESS")
    app_pw = os.environ.get("GMAIL_APP_PASSWORD")
    if gmail and app_pw:
        msg = EmailMessage()
        msg["Subject"] = title
        msg["From"] = gmail
        msg["To"] = os.environ.get("ALERT_EMAIL_TO", gmail)
        msg.set_content(message)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
            smtp.login(gmail, app_pw)
            smtp.send_message(msg)
        sent += 1

    if sent == 0:
        print("No notification method set (NTFY_TOPIC, DISCORD_WEBHOOK_URL or GMAIL_*).")
    return sent


# ---------- main ----------

def main():
    parser = argparse.ArgumentParser(description="VT open-seat alert")
    parser.add_argument("--dry-run", action="store_true", help="print only; no notify, no save")
    parser.add_argument("--test-notify", action="store_true", help="send a test notification")
    args = parser.parse_args()

    if args.test_notify:
        n = notify("VT seat alert test", "If you can read this, notifications work.")
        print(f"Test sent through {n} method(s).")
        return 0 if n else 1

    config = load_json(CONFIG_PATH, None)
    if not config:
        print(f"Missing or empty {CONFIG_PATH}")
        return 1
    state = load_json(STATE_PATH, {})  # {crn: "open" | "full"}

    newly_open = []
    new_state = dict(state)

    for i, course in enumerate(config["courses"]):
        if i:
            time.sleep(DELAY_BETWEEN_REQUESTS)
        subj, num = course["subject"], course["number"]
        watched = course["crns"]  # {crn: label}
        open_now = fetch_open_crns(config["term"], config.get("campus", "0"), subj, num)

        for crn, label in watched.items():
            status = "open" if crn in open_now else "full"
            was = state.get(crn, "full")  # unknown counts as full, so a first-run open alerts
            print(f"{crn}  {label:<32} {status}")
            if status == "open" and was != "open":
                newly_open.append(f"{crn} {label}")
            new_state[crn] = status

    if newly_open:
        title = f"Open seat: {len(newly_open)} section(s)"
        body = "Showing open on the public timetable:\n" + "\n".join(newly_open) + f"\n\n{HOKIE_SPA_HINT}"
        print("\n" + body)
        if not args.dry_run:
            notify(title, body)
    else:
        print("\nNo section changed from full to open.")

    if not args.dry_run and new_state != state:
        STATE_PATH.write_text(json.dumps(new_state, indent=2, sort_keys=True) + "\n")
        print(f"Saved {STATE_PATH.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
