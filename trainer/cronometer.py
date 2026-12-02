"""Cronometer nutrition data: CSV import plus optional automatic export download.

CSV: in Cronometer (web) -> More -> Account -> Export Data, download
"Servings" and "Daily Nutrition". Drop them in your Downloads folder (watched)
or upload them in the dashboard.

Auto-sync logs in as you and downloads the same exports. It relies on
Cronometer's undocumented web-app protocol (reimplemented from the
community gocronometer project), so it can break when Cronometer updates
their app. Cronometer limits personal exports to ~10/day; each sync uses 2.
"""
import csv
import hashlib
import io
import json
import re
from datetime import date, timedelta
from pathlib import Path

from . import db
from .config import KEYRING_SERVICE, watch_dir

# Map Cronometer column names (lowercased, unit stripped) -> our fixed columns
FIXED = {
    "energy": "kcal", "carbs": "carbs_g", "net carbs": None, "protein": "protein_g", "fat": "fat_g",
    "fiber": "fiber_g", "sodium": "sodium_mg", "potassium": "potassium_mg",
}
COL_RE = re.compile(r"^(.*?)\s*\(([^)]*)\)\s*$")


def _num(v):
    try:
        return float(str(v).replace(",", "")) if v not in (None, "") else None
    except ValueError:
        return None


def _nutrients(row: dict) -> dict:
    """All numeric columns of the form 'Name (unit)' -> {'Name (unit)': value}."""
    out = {}
    for k, v in row.items():
        if k and COL_RE.match(k):
            n = _num(v)
            if n is not None:
                out[k.strip()] = n
    return out


def _pick(nutr: dict, name: str):
    for k, v in nutr.items():
        m = COL_RE.match(k)
        if m and m.group(1).strip().lower() == name:
            return v
    return None


def detect_kind(header: list[str]) -> str | None:
    h = [c.strip().lower() for c in header]
    if "food name" in h:
        return "servings"
    if "date" in h and any(c.startswith("energy") for c in h) and "food name" not in h:
        return "daily"
    return None


def import_csv_text(text: str) -> str:
    text = text.lstrip("﻿")
    reader = csv.DictReader(io.StringIO(text))
    kind = detect_kind(reader.fieldnames or [])
    if not kind:
        raise ValueError("Not a Cronometer Servings or Daily Nutrition export")
    data = list(reader)
    if kind == "servings":
        dates = sorted({r.get("Day") or r.get("Date") for r in data if (r.get("Day") or r.get("Date"))})
        has_nutrients = any(_nutrients(r) for r in data[:20])
        with db.db() as c:
            for d in dates:
                c.execute("DELETE FROM food_servings WHERE date=? AND source='cronometer'", (d,))
            for r in data:
                d = r.get("Day") or r.get("Date")
                if not d:
                    continue
                n = _nutrients(r)
                c.execute(
                    "INSERT INTO food_servings(date,time,meal,food,amount,kcal,carbs_g,protein_g,fat_g,nutrients) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (d, r.get("Time"), r.get("Group"), r.get("Food Name"), r.get("Amount"),
                     _pick(n, "energy"), _pick(n, "carbs"), _pick(n, "protein"), _pick(n, "fat"), json.dumps(n)),
                )
        with db.db() as c:
            for d in dates:
                apply_corrections(c, d, daily=False)
        # Rebuild daily totals from servings only if the export has per-food nutrients
        # (Cronometer's automatic export doesn't; the Daily Nutrition export carries the totals then)
        if has_nutrients:
            for d in dates:
                _daily_from_servings(d)
        return f"servings: {len(data)} items over {len(dates)} days"
    # daily nutrition
    with db.db() as c:
        for r in data:
            d = r.get("Date")
            if not d:
                continue
            if (r.get("Completed") or "").lower() == "false" and not _num(r.get("Energy (kcal)")):
                continue
            n = _nutrients(r)
            c.execute(
                "INSERT OR REPLACE INTO daily_nutrition(date,kcal,carbs_g,protein_g,fat_g,fiber_g,sodium_mg,potassium_mg,nutrients) VALUES (?,?,?,?,?,?,?,?,?)",
                (d, _pick(n, "energy"), _pick(n, "carbs"), _pick(n, "protein"), _pick(n, "fat"),
                 _pick(n, "fiber"), _pick(n, "sodium"), _pick(n, "potassium"), json.dumps(n)),
            )
            apply_corrections(c, d, daily=True)
    return f"daily nutrition: {len(data)} days"


# ---------------------------------------------------------------- saved corrections (survive re-imports)

_KEYS = {"kcal": "Energy (kcal)", "carbs_g": "Carbs (g)", "protein_g": "Protein (g)", "fat_g": "Fat (g)", "fiber_g": "Fiber (g)"}


def apply_corrections(c, d: str, daily: bool = True):
    """Re-apply saved fixes for one day after it's (re)imported. daily=True adjusts the day's totals;
    daily=False updates the food entry itself (label + corrected numbers)."""
    for fix in c.execute("SELECT * FROM nutrition_corrections WHERE date=?", (d,)).fetchall():
        if daily:
            row = c.execute("SELECT nutrients FROM daily_nutrition WHERE date=?", (d,)).fetchone()
            if not row:
                continue
            n = json.loads(row["nutrients"] or "{}")
            for col, key in _KEYS.items():
                delta = fix["d_" + col] or 0
                if key in n:
                    n[key] = round(n[key] + delta, 2)
            c.execute("UPDATE daily_nutrition SET kcal=kcal+?, carbs_g=carbs_g+?, protein_g=protein_g+?, fat_g=fat_g+?, "
                      "fiber_g=COALESCE(fiber_g,0)+?, nutrients=? WHERE date=?",
                      (fix["d_kcal"] or 0, fix["d_carbs_g"] or 0, fix["d_protein_g"] or 0, fix["d_fat_g"] or 0,
                       fix["d_fiber_g"] or 0, json.dumps(n), d))
        else:
            n = {_KEYS[k]: round(fix[k], 2) for k in _KEYS if fix[k] is not None}
            c.execute("UPDATE food_servings SET food=COALESCE(?, food), kcal=?, carbs_g=?, protein_g=?, fat_g=?, nutrients=? "
                      "WHERE date=? AND food=?", (fix["new_label"], fix["kcal"], fix["carbs_g"], fix["protein_g"], fix["fat_g"],
                                                 json.dumps(n), d, fix["food"]))


def add_correction(d: str, food: str, new_label: str, note: str, logged: dict, corrected: dict):
    """Save a fix and apply it now. logged/corrected: {kcal, carbs_g, protein_g, fat_g, fiber_g} for the food."""
    delta = {k: corrected[k] - logged[k] for k in _KEYS}
    with db.db() as c:
        c.execute("DELETE FROM nutrition_corrections WHERE date=? AND food=?", (d, food))
        c.execute("INSERT INTO nutrition_corrections(date,food,new_label,note,kcal,carbs_g,protein_g,fat_g,fiber_g,"
                  "d_kcal,d_carbs_g,d_protein_g,d_fat_g,d_fiber_g) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (d, food, new_label, note, *(corrected[k] for k in _KEYS), *(delta[k] for k in _KEYS)))
        apply_corrections(c, d, daily=False)
        # apply only this fix's delta to today's stored totals (other fixes for the day are already applied)
        row = c.execute("SELECT nutrients FROM daily_nutrition WHERE date=?", (d,)).fetchone()
        if row:
            n = json.loads(row["nutrients"] or "{}")
            for col, key in _KEYS.items():
                if key in n:
                    n[key] = round(n[key] + delta[col], 2)
            c.execute("UPDATE daily_nutrition SET kcal=kcal+?, carbs_g=carbs_g+?, protein_g=protein_g+?, fat_g=fat_g+?, "
                      "fiber_g=COALESCE(fiber_g,0)+?, nutrients=? WHERE date=?",
                      (delta["kcal"], delta["carbs_g"], delta["protein_g"], delta["fat_g"], delta["fiber_g"], json.dumps(n), d))


def _daily_from_servings(d: str):
    totals: dict[str, float] = {}
    for r in db.rows("SELECT nutrients FROM food_servings WHERE date=?", (d,)):
        for k, v in json.loads(r["nutrients"] or "{}").items():
            totals[k] = totals.get(k, 0) + v
    if not totals:
        return
    db.execute(
        "INSERT OR REPLACE INTO daily_nutrition(date,kcal,carbs_g,protein_g,fat_g,fiber_g,sodium_mg,potassium_mg,nutrients) VALUES (?,?,?,?,?,?,?,?,?)",
        (d, _pick(totals, "energy"), _pick(totals, "carbs"), _pick(totals, "protein"), _pick(totals, "fat"),
         _pick(totals, "fiber"), _pick(totals, "sodium"), _pick(totals, "potassium"), json.dumps(totals)),
    )


def scan_watch_dir() -> list[str]:
    """Import any new Cronometer CSVs found in the watch folder."""
    out = []
    folder = watch_dir()
    if not folder.exists():
        return out
    for p in sorted(folder.glob("*.csv"), key=lambda p: p.stat().st_mtime)[-50:]:
        try:
            raw = p.read_bytes()
        except OSError:
            continue
        h = hashlib.sha256(raw).hexdigest()
        if db.one("SELECT 1 AS x FROM imported_files WHERE hash=?", (h,)):
            continue
        text = raw.decode("utf-8", errors="replace")
        first = text.lstrip("﻿").splitlines()[:1]
        if not first or not detect_kind(next(csv.reader(first))):
            db.execute("INSERT OR IGNORE INTO imported_files(hash, path) VALUES (?,?)", (h, str(p)))
            continue
        try:
            msg = import_csv_text(text)
            out.append(f"{p.name}: {msg}")
            db.log_sync("cronometer-csv", "ok", f"{p.name}: {msg}")
        except Exception as e:
            db.log_sync("cronometer-csv", "error", f"{p.name}: {e}")
        db.execute("INSERT OR IGNORE INTO imported_files(hash, path) VALUES (?,?)", (h, str(p)))
    return out


# ---------------------------------------------------------------- auto-sync

LOGIN_HTML = "https://cronometer.com/login/"
LOGIN_API = "https://cronometer.com/login"
GWT_URL = "https://cronometer.com/cronometer/app"
EXPORT_URL = "https://cronometer.com/export"
GWT_MODULE_BASE = "https://cronometer.com/cronometer/"
GWT_PERMUTATION = "7B121DC5483BF272B1BC1916DA9FA963"
GWT_HEADER = "2D6A926E3729946302DC68073CB0D550"
GWT_HEADERS = {
    "content-type": "text/x-gwt-rpc; charset=UTF-8",
    "x-gwt-module-base": GWT_MODULE_BASE,
    "x-gwt-permutation": GWT_PERMUTATION,
}
_SVC = f"7|0|{{n}}|{GWT_MODULE_BASE}|{GWT_HEADER}|com.cronometer.shared.rpc.CronometerService|"
AUTH_BODY = _SVC.format(n=5) + "authenticate|java.lang.Integer/3438268394|1|2|3|4|1|5|5|-300|"
TOKEN_BODY = (_SVC.format(n=8) + "generateAuthorizationToken|java.lang.String/2004016611|I|"
              "com.cronometer.shared.user.AuthScope/2065601159|{nonce}|1|2|3|4|4|5|6|6|7|8|{uid}|3600|7|2|")
LOGOUT_BODY = _SVC.format(n=6) + "logout|java.lang.String/2004016611|{nonce}|1|2|3|4|1|5|6|"


def save_credentials(username: str, password: str):
    import keyring

    keyring.set_password(KEYRING_SERVICE, "cronometer_username", username)
    keyring.set_password(KEYRING_SERVICE, "cronometer_password", password)


def _credentials():
    import keyring

    u = keyring.get_password(KEYRING_SERVICE, "cronometer_username")
    p = keyring.get_password(KEYRING_SERVICE, "cronometer_password")
    if not (u and p):
        raise RuntimeError("Cronometer auto-sync not set up. Run: python -m trainer.cli cronometer-login")
    return u, p


def has_credentials() -> bool:
    try:
        _credentials()
        return True
    except Exception:
        return False


def auto_sync(days: int = 2) -> str:
    import requests
    from bs4 import BeautifulSoup

    username, password = _credentials()
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0"
    try:
        r = s.get(LOGIN_HTML, timeout=30)
        r.raise_for_status()
        tag = BeautifulSoup(r.text, "html.parser").find("input", attrs={"name": "anticsrf"})
        if not tag:
            raise RuntimeError("Cronometer login page changed (no anticsrf token)")
        r = s.post(LOGIN_API, data={"anticsrf": tag["value"], "username": username, "password": password}, timeout=30)
        r.raise_for_status()
        if (r.json() or {}).get("error"):
            raise RuntimeError(f"Cronometer login failed: {r.json()['error']}")
        nonce = s.cookies.get("sesnonce")
        r = s.post(GWT_URL, data=AUTH_BODY, headers=GWT_HEADERS, timeout=30)
        r.raise_for_status()
        nonce = s.cookies.get("sesnonce") or nonce
        m = re.search(r"OK\[(\d*),", r.text)
        if not m:
            raise RuntimeError("Cronometer protocol changed (authenticate). Use CSV export instead.")
        uid = m.group(1)
        end = date.today()
        start = end - timedelta(days=days - 1)
        results = []
        for gen in ("servings", "dailySummary"):
            r = s.post(GWT_URL, data=TOKEN_BODY.format(nonce=nonce, uid=uid), headers=GWT_HEADERS, timeout=30)
            r.raise_for_status()
            tm = re.search(r'"(.*)"', r.text)
            if not tm:
                raise RuntimeError("Cronometer protocol changed (token). Use CSV export instead.")
            r = s.get(EXPORT_URL, params={"nonce": tm.group(1), "generate": gen, "start": start.isoformat(), "end": end.isoformat()},
                      headers={"sec-fetch-dest": "document", "sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin"}, timeout=60)
            r.raise_for_status()
            results.append(import_csv_text(r.text))
        try:
            s.post(GWT_URL, data=LOGOUT_BODY.format(nonce=nonce), headers=GWT_HEADERS, timeout=15)
        except Exception:
            pass
        msg = "; ".join(results)
        db.log_sync("cronometer-auto", "ok", msg)
        return msg
    except Exception as e:
        db.log_sync("cronometer-auto", "error", f"{type(e).__name__}: {e}")
        raise
