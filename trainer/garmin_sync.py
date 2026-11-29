"""Pull activities and daily wellness from Garmin Connect.

Uses the unofficial `garminconnect` library. Credentials are entered once via
`python -m trainer.cli garmin-login`; after that only the saved session tokens
in data/garmin_tokens are used, so your password is never stored.
"""
import json
from datetime import date, timedelta

from . import db, metrics
from .config import GARMIN_TOKENS


def sport_of(type_key: str) -> str:
    t = (type_key or "").lower()
    if "swim" in t:
        return "swim"
    if any(k in t for k in ("cycl", "bik", "ride", "spin")):
        return "bike"
    if any(k in t for k in ("run", "treadmill")):
        return "run"
    if "strength" in t or "fitness_equipment" in t:
        return "strength"
    if "multi" in t or "triathlon" in t:
        return "brick"
    return "other"


def client():
    from garminconnect import Garmin

    if not GARMIN_TOKENS.exists():
        raise RuntimeError("Garmin not connected. Run: python -m trainer.cli garmin-login")
    g = Garmin()
    g.login(str(GARMIN_TOKENS))
    return g


def interactive_login(email: str, password: str):
    from garminconnect import Garmin

    g = Garmin(email, password, prompt_mfa=lambda: input("Garmin MFA code: ").strip())
    g.login(str(GARMIN_TOKENS))
    return g


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


def _g(d, *path):
    for p in path:
        if d is None:
            return None
        d = d[p] if isinstance(d, list) and isinstance(p, int) and len(d) > p else (d.get(p) if isinstance(d, dict) else None)
    return d


def upsert_activity(a: dict, profile: dict):
    start = a.get("startTimeLocal") or ""
    sport = sport_of(_g(a, "activityType", "typeKey"))
    row = {
        "id": str(a.get("activityId")),
        "date": start[:10],
        "start_time": start,
        "sport": sport,
        "name": a.get("activityName"),
        "duration_s": a.get("duration") or a.get("movingDuration"),
        "distance_m": a.get("distance"),
        "avg_hr": a.get("averageHR"),
        "max_hr": a.get("maxHR"),
        "avg_power": a.get("avgPower"),
        "np": a.get("normPower"),
        "calories": a.get("calories"),
        "garmin_load": a.get("activityTrainingLoad"),
        "aerobic_te": a.get("aerobicTrainingEffect"),
        "anaerobic_te": a.get("anaerobicTrainingEffect"),
    }
    row["tss"] = metrics.estimate_tss(row, profile)
    row["raw"] = json.dumps(a)
    cols = ",".join(row)
    db.execute(
        f"INSERT OR REPLACE INTO activities({cols}) VALUES ({','.join('?' * len(row))})",
        tuple(row.values()),
    )


def sync_wellness_day(g, d: str):
    s = _safe(g.get_user_summary, d) or {}
    sleep = _safe(g.get_sleep_data, d) or {}
    hrv = _safe(g.get_hrv_data, d) or {}
    tr = _safe(g.get_training_readiness, d) or []
    sleep_s = _g(sleep, "dailySleepDTO", "sleepTimeSeconds")
    row = {
        "date": d,
        "resting_hr": s.get("restingHeartRate"),
        "hrv": _g(hrv, "hrvSummary", "lastNightAvg"),
        "hrv_status": _g(hrv, "hrvSummary", "status"),
        "sleep_hours": round(sleep_s / 3600, 2) if sleep_s else None,
        "sleep_score": _g(sleep, "dailySleepDTO", "sleepScores", "overall", "value"),
        "body_battery_high": s.get("bodyBatteryHighestValue"),
        "body_battery_low": s.get("bodyBatteryLowestValue"),
        "stress_avg": s.get("averageStressLevel"),
        "steps": s.get("totalSteps"),
        "readiness": _g(tr, 0, "score") if isinstance(tr, list) else _g(tr, "score"),
        "active_kcal": s.get("activeKilocalories"),
        "total_kcal": s.get("totalKilocalories"),
    }
    existing = db.one("SELECT weight_kg FROM wellness WHERE date=?", (d,))
    row["weight_kg"] = existing["weight_kg"] if existing else None
    row["raw"] = json.dumps({"summary": s, "hrv": _g(hrv, "hrvSummary")})
    cols = ",".join(row)
    db.execute(f"INSERT OR REPLACE INTO wellness({cols}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))


def sync_weight(g, start: str, end: str):
    bc = _safe(g.get_body_composition, start, end) or {}
    for w in bc.get("dateWeightList") or []:
        d = w.get("calendarDate")
        kg = (w.get("weight") or 0) / 1000
        if d and kg:
            db.execute("INSERT INTO wellness(date, weight_kg) VALUES (?,?) ON CONFLICT(date) DO UPDATE SET weight_kg=excluded.weight_kg", (d, round(kg, 2)))


# ------------------------------------------------------------ Personal API (official)

DATE_KEYS = ("calendarDate", "summaryDate", "date", "startDate", "statisticsStartDate")


def _find(obj, *names):
    """First value for any of `names` anywhere in a nested JSON structure (depth-first)."""
    if isinstance(obj, dict):
        for n in names:
            if obj.get(n) is not None:
                return obj[n]
        for v in obj.values():
            r = _find(v, *names)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find(v, *names)
            if r is not None:
                return r
    return None


def _by_date(resp) -> dict[str, dict]:
    """Index a range response (list, or object holding a list) by its per-day date field."""
    items = resp
    if isinstance(resp, dict):
        items = next((v for v in resp.values() if isinstance(v, list)), [resp])
    out = {}
    for it in items or []:
        if isinstance(it, dict):
            d = next((str(it[k])[:10] for k in DATE_KEYS if it.get(k)), None)
            if d:
                out[d] = it
    return out


def _num(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _body_battery_range(item: dict):
    vals = []
    for pair in item.get("bodyBatteryValuesArray") or []:
        if isinstance(pair, list) and len(pair) >= 2 and isinstance(pair[-1], (int, float)):
            vals.append(pair[-1] if len(pair) == 2 else pair[2] if isinstance(pair[2], (int, float)) else pair[1])
    hi = _num(_find(item, "bodyBatteryHighestValue", "highestValue", "maxBodyBattery")) or (max(vals) if vals else None)
    lo = _num(_find(item, "bodyBatteryLowestValue", "lowestValue", "minBodyBattery")) or (min(vals) if vals else None)
    return hi, lo


def _path(d, *keys):
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def sync_personal(days: int) -> str:
    """Pull from the Personal API using range endpoints (a few requests per month of data)."""
    from .garmin_personal import PersonalClient

    profile = db.get_profile()
    g = PersonalClient()
    end = date.today()
    start = end - timedelta(days=days - 1)
    errors = []

    def call(name, fn, *a):
        try:
            return fn(*a)
        except Exception as e:
            errors.append(f"{name}: {type(e).__name__}: {e}"[:200])
            return None

    acts = call("activities", g.activities, start.isoformat(), end.isoformat()) or []
    for a in acts:
        upsert_activity(a, profile)

    filled = 0
    win = start
    while win <= end:
        wend = min(win + timedelta(days=27), end)
        s, e = win.isoformat(), wend.isoformat()
        summaries = _by_date(call("daily summaries", g.daily_summaries, s, e))
        sleeps = _by_date(call("sleep", g.sleep_range, s, e))
        hrvs = _by_date(call("hrv", g.hrv_range, s, e))
        weights = call("weight", g.weight, s, e) or {}
        for item in call("vo2max", g.vo2max, s, e) or []:
            for key, col in (("generic", "vo2max_run"), ("cycling", "vo2max_bike")):
                v = item.get(key) if isinstance(item, dict) else None
                if isinstance(v, dict) and v.get("calendarDate") and (v.get("vo2MaxPreciseValue") or v.get("vo2MaxValue")):
                    db.execute(f"INSERT INTO wellness(date, {col}) VALUES (?,?) ON CONFLICT(date) DO UPDATE SET {col}=excluded.{col}",
                               (v["calendarDate"][:10], round(float(v.get("vo2MaxPreciseValue") or v["vo2MaxValue"]), 1)))
        for i in range((wend - win).days + 1):
            d = (win + timedelta(days=i)).isoformat()
            sm, sl, hv = summaries.get(d, {}), sleeps.get(d, {}), hrvs.get(d, {})
            sleep_s = _num(sl.get("sleepTimeSeconds"))
            score = _path(sl, "sleepScores", "overall", "value") or _find(sl, "overallScore", "sleepScore")
            row = {
                "date": d,
                "resting_hr": _num(_path(sm, "heartRate", "restingValue") or sm.get("restingHeartRate")),
                "hrv": _num(hv.get("lastNightAvg")),
                "hrv_status": hv.get("status"),
                "sleep_hours": round(sleep_s / 3600, 2) if sleep_s else None,
                "sleep_score": _num(score) if not isinstance(score, dict) else None,
                "body_battery_high": _num(_path(sm, "bodyBattery", "maxValue")),
                "body_battery_low": _num(_path(sm, "bodyBattery", "minValue")),
                "stress_avg": _num(_path(sm, "stress", "avgLevel")),
                "steps": _num(_path(sm, "movement", "steps", "value")),
                "readiness": None,  # not offered by the Personal API
                "active_kcal": _num(_path(sm, "calories", "burnedActive")),
                "total_kcal": _num(_path(sm, "calories", "burnedTotal")),
            }
            if not any(v is not None for k, v in row.items() if k not in ("date", "readiness")):
                continue
            filled += 1
            existing = db.one("SELECT weight_kg, vo2max_run, vo2max_bike FROM wellness WHERE date=?", (d,))
            row["weight_kg"] = existing["weight_kg"] if existing else None
            row["vo2max_run"] = existing["vo2max_run"] if existing else None
            row["vo2max_bike"] = existing["vo2max_bike"] if existing else None
            row["raw"] = json.dumps({"summary": sm, "hrv": hv, "sleep": sl})
            cols = ",".join(row)
            db.execute(f"INSERT OR REPLACE INTO wellness({cols}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
        for item in weights.get("dailyWeightSummaries") or [] if isinstance(weights, dict) else []:
            d = str(item.get("summaryDate") or "")[:10]
            grams = _num(_path(item, "latestWeight", "weight") or item.get("maxWeight"))
            if d and grams:
                kg = grams / 1000 if grams > 500 else grams
                db.execute("INSERT INTO wellness(date, weight_kg) VALUES (?,?) ON CONFLICT(date) DO UPDATE SET weight_kg=excluded.weight_kg", (d, round(kg, 2)))
        win = wend + timedelta(days=1)

    metrics.match_plan_to_activities(start.isoformat(), end.isoformat())
    msg = f"{len(acts)} activities, {filled}/{days} days of wellness (Personal API)"
    if errors:
        msg += f"; {len(errors)} errors: " + " | ".join(errors[:3])
        db.log_sync("garmin", "partial", msg)
        if not acts and not filled:
            raise RuntimeError(msg)
    return msg


def check_personal(day: str | None = None) -> dict:
    """Shapes (keys only, no values) of each Personal API response, to verify field mapping."""
    from .garmin_personal import PersonalClient

    g = PersonalClient()
    day = day or (date.today() - timedelta(days=1)).isoformat()

    def shape(o, depth=0):
        if isinstance(o, dict):
            return {k: shape(v, depth + 1) for k, v in list(o.items())[:40]} if depth < 3 else "{...}"
        if isinstance(o, list):
            return [shape(o[0], depth + 1), f"({len(o)} items)"] if o else []
        return type(o).__name__

    out = {}
    for name, fn in [("activities", lambda: g.activities(day, day)), ("daily_summaries", lambda: g.daily_summaries(day, day)),
                     ("body_battery", lambda: g.body_battery(day, day)), ("heart_rate", lambda: g.heart_rate(day)),
                     ("sleep", lambda: g.sleep(day)), ("hrv", lambda: g.hrv(day)), ("weight", lambda: g.weight(day, day)),
                     ("stress", lambda: g.stress(day, day)), ("steps", lambda: g.steps(day, day))]:
        try:
            out[name] = shape(fn())
        except Exception as e:
            out[name] = f"ERROR {type(e).__name__}: {e}"
    return out


def connected() -> bool:
    from .garmin_personal import has_key

    return has_key() or GARMIN_TOKENS.exists()


def sync(days: int = 3) -> str:
    """Sync the last `days` days (use a larger number for the first backfill).

    Uses the official Personal API key when one is saved, otherwise the unofficial login tokens."""
    from .garmin_personal import has_key

    if has_key():
        try:
            msg = sync_personal(days)
            if "errors:" not in msg:
                db.log_sync("garmin", "ok", msg)
            return msg
        except Exception as e:
            db.log_sync("garmin", "error", f"{type(e).__name__}: {e}")
            raise
    profile = db.get_profile()
    try:
        g = client()
        end = date.today()
        start = end - timedelta(days=days - 1)
        acts = g.get_activities_by_date(start.isoformat(), end.isoformat()) or []
        for a in acts:
            upsert_activity(a, profile)
        for i in range(days):
            sync_wellness_day(g, (start + timedelta(days=i)).isoformat())
        sync_weight(g, start.isoformat(), end.isoformat())
        metrics.match_plan_to_activities(start.isoformat(), end.isoformat())
        msg = f"{len(acts)} activities, {days} days of wellness"
        db.log_sync("garmin", "ok", msg)
        return msg
    except Exception as e:
        db.log_sync("garmin", "error", f"{type(e).__name__}: {e}")
        raise
