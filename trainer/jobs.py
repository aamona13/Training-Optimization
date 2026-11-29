"""Scheduled jobs: data sync, morning brief, evening summary, weekly plan refresh."""
import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler

from . import coach, cronometer, db, garmin_sync, metrics, notify
from .config import env

_scheduler: BackgroundScheduler | None = None


def report_times() -> tuple[str, str]:
    """(morning, evening) as HH:MM - set in Settings, else .env, else 06:00 / 21:00."""
    p = db.get_profile()
    return (p.get("morning_time") or env("MORNING_TIME", "06:00"), p.get("evening_time") or env("EVENING_TIME", "21:00"))


def _hm(s: str) -> tuple[int, int]:
    h, m = s.split(":")[:2]
    return int(h), int(m)


def reschedule():
    """Apply new report times to the running scheduler."""
    if not _scheduler:
        return
    (mh, mm), (eh, em) = (_hm(t) for t in report_times())
    _scheduler.reschedule_job("morning", trigger="cron", hour=mh, minute=mm)
    _scheduler.reschedule_job("evening", trigger="cron", hour=eh, minute=em)

log = logging.getLogger("trainer.jobs")


def restart_if_db_broken(e: Exception):
    """A 'disk I/O error' means this process has lost its handle on the database (e.g. after sleep/wake).
    Exit so the background service (launchd KeepAlive) starts a fresh process."""
    import os
    import sqlite3
    import threading

    if isinstance(e, sqlite3.OperationalError) and "disk i/o" in str(e).lower():
        log.error("database I/O error; restarting the app process")
        threading.Timer(0.5, os._exit, (3,)).start()
        return True
    return False


def _try(name, fn, *a, **k):
    try:
        return fn(*a, **k)
    except Exception as e:
        log.warning("%s failed: %s", name, e)
        if restart_if_db_broken(e):
            return None
        try:
            db.log_sync(name, "error", f"{type(e).__name__}: {e}")
        except Exception as e2:
            restart_if_db_broken(e2)
        return None


def sync_all(garmin_days: int = 3):
    if garmin_sync.connected():
        _try("garmin", garmin_sync.sync, garmin_days)
    _try("cronometer-csv", cronometer.scan_watch_dir)


def ensure_plan():
    """Keep at least 7 days of plan ahead; extend to 14 when it runs short."""
    ahead = metrics.d2s(datetime.now().date() + timedelta(days=7))
    if not db.one("SELECT 1 AS x FROM planned_workouts WHERE date >= ?", (ahead,)):
        last = db.one("SELECT MAX(date) d FROM planned_workouts")
        start = max(db.today(), metrics.d2s(metrics.s2d(last["d"]) + timedelta(days=1))) if last and last["d"] else db.today()
        _try("plan", coach.generate_plan, 14, start)


def morning_job():
    sync_all()
    ensure_plan()
    if _try("morning", coach.morning_brief) is not None:
        notify.send_report(db.today(), "morning")


def evening_job():
    if db.get_profile().get("cronometer_autosync") and cronometer.has_credentials():
        _try("cronometer-auto", cronometer.auto_sync, 2)
    sync_all()
    if _try("evening", coach.evening_report) is not None:
        notify.send_report(db.today(), "evening")


def catch_up():
    """Run anything missed while the Mac was asleep or the app was off."""
    now = datetime.now()
    (mh, mm), (eh, em) = (_hm(t) for t in report_times())
    today = db.today()
    if now.replace(hour=eh, minute=em) <= now and not db.one("SELECT 1 AS x FROM reports WHERE date=? AND kind='evening'", (today,)):
        evening_job()
    elif now.replace(hour=mh, minute=mm) <= now < now.replace(hour=12, minute=0) and not db.one(
            "SELECT 1 AS x FROM reports WHERE date=? AND kind='morning'", (today,)):
        morning_job()


def start() -> BackgroundScheduler:
    global _scheduler
    s = BackgroundScheduler(job_defaults={"misfire_grace_time": 3 * 3600, "coalesce": True})
    (mh, mm), (eh, em) = (_hm(t) for t in report_times())
    s.add_job(morning_job, "cron", hour=mh, minute=mm, id="morning")
    s.add_job(evening_job, "cron", hour=eh, minute=em, id="evening")
    s.add_job(sync_all, "cron", hour="5-23", minute="*/20", kwargs={"garmin_days": 2}, id="sync")
    s.add_job(lambda: _try("cronometer-csv", cronometer.scan_watch_dir), "interval", minutes=5, id="watch")
    s.add_job(catch_up, "date", run_date=datetime.now() + timedelta(seconds=20), id="catchup")
    s.start()
    _scheduler = s
    return s
