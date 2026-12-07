"""Pull activities and daily wellness from the official Garmin Personal API."""
import json
from datetime import date, timedelta

from . import db, metrics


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


def connected() -> bool:
    from .garmin_personal import has_key

    return has_key()


def sync(days: int = 3) -> str:
    """Sync the last `days` days (use a larger number for the first backfill)."""
    try:
        msg = sync_personal(days)
        if "errors:" not in msg:
            db.log_sync("garmin", "ok", msg)
        return msg
    except Exception as e:
        db.log_sync("garmin", "error", f"{type(e).__name__}: {e}")
        raise
