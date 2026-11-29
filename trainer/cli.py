"""Command line: python -m trainer.cli <command>"""
import argparse
import getpass
import json
import sys

from . import db


def _replace_running_server(port: int):
    """If an older copy of this app is already serving on `port`, stop it so the new one can start.

    Only processes running `trainer.cli serve` are stopped; anything else on the port is left alone."""
    import os
    import signal
    import subprocess
    import time

    try:
        pids = subprocess.run(["lsof", "-tiTCP:%d" % port, "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split()
    except FileNotFoundError:
        return
    for pid in pids:
        cmd = subprocess.run(["ps", "-o", "command=", "-p", pid], capture_output=True, text=True).stdout
        if "trainer.cli serve" in cmd and int(pid) != os.getpid():
            print(f"Stopping the previous copy of the app (pid {pid})...", flush=True)
            os.kill(int(pid), signal.SIGTERM)
            for _ in range(50):
                time.sleep(0.1)
                if not subprocess.run(["lsof", "-tiTCP:%d" % port, "-sTCP:LISTEN"], capture_output=True, text=True).stdout.strip():
                    break
        elif pid:
            print(f"Port {port} is used by another program (pid {pid}). Use --port to pick another port.", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="trainer")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the dashboard + scheduler")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    sub.add_parser("garmin-key", help="save your Garmin Personal API key in the macOS Keychain (recommended)")
    s = sub.add_parser("garmin-check", help="show the shape of each Garmin Personal API response (no values)")
    s.add_argument("--date")
    sub.add_parser("garmin-login", help="fallback: log in with email/password (unofficial) and save session tokens")
    sub.add_parser("cronometer-login", help="save Cronometer login in the macOS Keychain for auto-sync")
    s = sub.add_parser("sync", help="sync Garmin + import Cronometer CSVs")
    s.add_argument("--days", type=int, default=3)
    s = sub.add_parser("backfill", help="first-time Garmin history import")
    s.add_argument("--days", type=int, default=120)
    s = sub.add_parser("import", help="import Cronometer CSV file(s)")
    s.add_argument("files", nargs="+")
    sub.add_parser("cronometer-sync", help="download today's+yesterday's Cronometer data automatically")
    s = sub.add_parser("plan", help="generate the training plan")
    s.add_argument("--days", type=int, default=14)
    s.add_argument("--start")
    s.add_argument("--instructions", default="")
    s = sub.add_parser("morning", help="write today's morning brief")
    s.add_argument("--send", action="store_true")
    s = sub.add_parser("evening", help="write today's evening summary")
    s.add_argument("--send", action="store_true")
    sub.add_parser("test-push", help="send a test push notification")
    sub.add_parser("demo", help="load 120 days of fake data to try the dashboard")
    sub.add_parser("clear-demo", help="remove the fake demo data")
    a = ap.parse_args(argv)
    db.init()

    if a.cmd == "serve":
        import uvicorn

        _replace_running_server(a.port)
        uvicorn.run("trainer.app:app", host=a.host, port=a.port)
    elif a.cmd == "garmin-key":
        from . import garmin_personal

        key = getpass.getpass("Paste your Garmin Personal API key (input hidden): ").strip()
        if not key:
            print("No key entered."); return
        garmin_personal.save_key(key)
        garmin_personal.PersonalClient().token()
        print("Key saved in Keychain and accepted by Garmin. Now run: python -m trainer.cli backfill")
    elif a.cmd == "garmin-check":
        from . import garmin_sync

        print(json.dumps(garmin_sync.check_personal(a.date), indent=1))
    elif a.cmd == "garmin-login":
        from . import garmin_sync

        email = input("Garmin email: ").strip()
        pw = getpass.getpass("Garmin password (not stored): ")
        garmin_sync.interactive_login(email, pw)
        print("Garmin connected. Tokens saved in data/garmin_tokens. Now run: python -m trainer.cli backfill")
    elif a.cmd == "cronometer-login":
        from . import cronometer

        u = input("Cronometer email: ").strip()
        pw = getpass.getpass("Cronometer password (saved in macOS Keychain): ")
        cronometer.save_credentials(u, pw)
        print("Testing..."); print(cronometer.auto_sync(1))
        db.set_profile({"cronometer_autosync": True})
        print("Auto-sync enabled.")
    elif a.cmd in ("sync", "backfill"):
        from . import cronometer, garmin_sync

        print("Garmin:", garmin_sync.sync(a.days))
        print("Cronometer CSVs:", cronometer.scan_watch_dir() or "none new")
    elif a.cmd == "import":
        from . import cronometer

        from . import mynetdiary

        for f in a.files:
            if f.lower().endswith((".xls", ".xlsx")):
                print(f, mynetdiary.import_xls(path=f))
            else:
                print(f, cronometer.import_csv_text(open(f, encoding="utf-8", errors="replace").read()))
    elif a.cmd == "cronometer-sync":
        from . import cronometer

        print(cronometer.auto_sync(2))
    elif a.cmd == "plan":
        from . import coach

        print(coach.generate_plan(a.days, a.start, a.instructions))
    elif a.cmd in ("morning", "evening"):
        from . import coach, notify

        r = coach.morning_brief() if a.cmd == "morning" else coach.evening_report()
        print(r["content"], "\n\nPUSH:", r["push_text"])
        if a.send:
            print("sent" if notify.send_report(db.today(), a.cmd) else "send failed (check NTFY_TOPIC)")
    elif a.cmd == "test-push":
        from . import notify

        print("sent" if notify.send("Ironman Trainer", "Test notification - push is working.") else "failed - check NTFY_TOPIC in .env")
    elif a.cmd == "demo":
        from . import demo

        demo.load()
    elif a.cmd == "clear-demo":
        from . import demo

        demo.clear()


if __name__ == "__main__":
    sys.exit(main())
