"""Push notifications via ntfy (https://ntfy.sh)."""
import requests

from . import db
from .config import dashboard_url, ntfy_server, ntfy_topic


def send(title: str, message: str, tags: str = "", priority: str = "default") -> bool:
    topic = ntfy_topic()
    if not topic:
        db.log_sync("ntfy", "skipped", "NTFY_TOPIC not set")
        return False
    try:
        r = requests.post(
            f"{ntfy_server()}/{topic}",
            data=message.encode("utf-8"),
            headers={"Title": title.encode("ascii", "ignore").decode(), "Tags": tags, "Priority": priority,
                     "Click": dashboard_url()},
            timeout=20,
        )
        r.raise_for_status()
        return True
    except Exception as e:
        db.log_sync("ntfy", "error", str(e))
        return False


def send_report(day: str, kind: str):
    r = db.one("SELECT * FROM reports WHERE date=? AND kind=?", (day, kind))
    if not r:
        return False
    title = "Good morning - today's goals" if kind == "morning" else "Today's training summary"
    ok = send(title, r["push_text"], tags="sunrise" if kind == "morning" else "checkered_flag")
    if ok:
        db.execute("UPDATE reports SET sent=1 WHERE id=?", (r["id"],))
    return ok
