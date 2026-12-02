import base64
import json
import secrets
import sqlite3
from datetime import timedelta
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import activity, coach, readiness, cronometer, db, garmin_personal, garmin_sync, jobs, metrics, notify, plan_view
from .config import GARMIN_TOKENS, env, has_claude, ntfy_topic

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Ironman Trainer")
db.init()


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    pw = env("DASHBOARD_PASSWORD")
    if pw:
        h = request.headers.get("authorization", "")
        ok = False
        if h.startswith("Basic "):
            try:
                _, _, given = base64.b64decode(h[6:]).decode().partition(":")
                ok = secrets.compare_digest(given, pw)
            except Exception:
                ok = False
        if not ok:
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="trainer"'})
    return await call_next(request)


@app.exception_handler(sqlite3.OperationalError)
async def db_error(request: Request, exc: sqlite3.OperationalError):
    if jobs.restart_if_db_broken(exc):
        return JSONResponse({"detail": "The app is restarting to reconnect to its database. Refresh in a few seconds."}, status_code=503)
    return JSONResponse({"detail": f"Database error: {exc}"}, status_code=500)


@app.on_event("startup")
def _startup():
    # TRAINER_DISABLE_JOBS=1: no syncing or scheduled reports (used for demo/screenshot copies)
    app.state.scheduler = None if env("TRAINER_DISABLE_JOBS") else jobs.start()


def _err(e: Exception):
    raise HTTPException(status_code=400, detail=f"{type(e).__name__}: {e}")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/api/status")
def status():
    return {
        "claude": has_claude(), "ntfy": bool(ntfy_topic()), "garmin": garmin_sync.connected(), "garmin_mode": "Personal API key" if garmin_personal.has_key() else ("unofficial login" if GARMIN_TOKENS.exists() else None),
        "cronometer_auto": cronometer.has_credentials(), "watch_dir": str(cronometer.watch_dir()),
        "last_syncs": db.rows("SELECT * FROM sync_log ORDER BY id DESC LIMIT 15"),
        "demo": bool(db.one("SELECT 1 AS x FROM activities WHERE source='demo' LIMIT 1")),
    }


@app.get("/api/today")
def today(day: str | None = None):
    day = day or db.today()
    p = db.get_profile()
    back = max(1, (metrics.s2d(db.today()) - metrics.s2d(day)).days + 1)
    fit = [f for f in metrics.fitness_series(days_back=back, days_forward=0) if f["date"] <= day]
    yesterday = metrics.d2s(metrics.s2d(day) - timedelta(days=1))
    return {
        "date": day, "profile": p,
        "days_to_race": (metrics.s2d(p["race_date"]) - metrics.s2d(day)).days if p.get("race_date") else None,
        "workouts": plan_view.enrich(db.rows("SELECT * FROM planned_workouts WHERE date=? ORDER BY id", (day,)), p),
        "activities": db.rows("SELECT id,date,start_time,sport,name,duration_s,distance_m,avg_hr,avg_power,tss FROM activities WHERE date=? ORDER BY start_time", (day,)),
        "is_today": day == db.today(),
        "targets": metrics.nutrition_targets(day),
        "nutrition": db.one("SELECT date,kcal,carbs_g,protein_g,fat_g,sodium_mg FROM daily_nutrition WHERE date=?", (day,)),
        "wellness": db.one("SELECT date,resting_hr,hrv,hrv_status,sleep_hours,sleep_score,body_battery_high,readiness,weight_kg FROM wellness WHERE date=?", (day,)),
        "baselines": {"hrv": metrics.baseline("hrv", day), "resting_hr": metrics.baseline("resting_hr", day), "sleep_hours": metrics.baseline("sleep_hours", day)},
        "flags": metrics.recovery_flags(day),
        "fitness": fit[-1] if fit else None,
        "readiness": readiness.readiness_series(day, day).get(day),
        "compliance": metrics.compliance(28),
        "morning": db.one("SELECT * FROM reports WHERE date=? AND kind='morning'", (day,)),
        "evening": db.one("SELECT * FROM reports WHERE kind='evening' AND date IN (?,?) ORDER BY date DESC LIMIT 1", (day, yesterday)),
    }


@app.get("/api/plan")
def plan(start: str | None = None, days: int = 21):
    start = start or metrics.d2s(metrics.s2d(db.today()) - timedelta(days=metrics.s2d(db.today()).weekday()))
    end = metrics.d2s(metrics.s2d(start) + timedelta(days=days - 1))
    ws = plan_view.enrich(db.rows("SELECT * FROM planned_workouts WHERE date BETWEEN ? AND ? ORDER BY date, id", (start, end)), db.get_profile())
    acts = db.rows("SELECT id,date,sport,name,duration_s,distance_m,tss FROM activities WHERE date BETWEEN ? AND ? ORDER BY start_time", (start, end))
    return {"start": start, "end": end, "workouts": ws, "activities": acts}


@app.post("/api/plan/generate")
def plan_generate(body: dict = Body(default={})):
    try:
        r = coach.generate_plan(int(body.get("days") or 14), body.get("start"), body.get("instructions") or "")
        return {"rationale": r}
    except Exception as e:
        _err(e)


@app.patch("/api/workouts/{wid}")
def workout_update(wid: int, body: dict = Body(...)):
    allowed = {k: v for k, v in body.items() if k in ("status", "date", "title", "description", "duration_min", "target_tss")}
    if not allowed:
        raise HTTPException(400, "nothing to update")
    sets = ",".join(f"{k}=?" for k in allowed)
    db.execute(f"UPDATE planned_workouts SET {sets} WHERE id=?", (*allowed.values(), wid))
    return db.one("SELECT * FROM planned_workouts WHERE id=?", (wid,))


@app.get("/api/activities/{aid}")
def activity_get(aid: str):
    d = activity.activity_detail(aid)
    if not d:
        raise HTTPException(404, "activity not found")
    return d


@app.post("/api/activities/{aid}/insight")
def activity_insight(aid: str):
    try:
        return activity.coach_insight(aid)
    except Exception as e:
        _err(e)


@app.get("/api/workouts/{wid}")
def workout_get(wid: int):
    d = activity.workout_detail(wid)
    if not d:
        raise HTTPException(404, "workout not found")
    return d


@app.get("/api/comments")
def comments(limit: int = 100):
    return db.rows("SELECT * FROM comments ORDER BY id DESC LIMIT ?", (limit,))[::-1]


@app.post("/api/comments")
def comment(body: dict = Body(...)):
    text = (body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "empty comment")
    try:
        return coach.reply_to_comment(text, body.get("date") or db.today(), body.get("workout_id"))
    except Exception as e:
        _err(e)


@app.get("/api/trends")
def trends(days: int = 120, end: str | None = None):
    end = end or db.today()
    start = metrics.d2s(metrics.s2d(end) - timedelta(days=days))
    return {
        "fitness": metrics.fitness_series(days_back=days, days_forward=28),
        "weekly": metrics.weekly_volume(max(4, days // 7)),
        "wellness": db.rows("SELECT date,resting_hr,hrv,sleep_hours,sleep_score,body_battery_high,readiness,weight_kg,vo2max_run,vo2max_bike FROM wellness WHERE date>=? AND date<=? ORDER BY date", (start, end)),
        "compliance": metrics.compliance(28),
    }


@app.get("/api/nutrition")
def nutrition(days: int = 30, day: str | None = None):
    day = day or db.today()
    start = metrics.d2s(metrics.s2d(day) - timedelta(days=days - 1))
    daily = db.rows("SELECT date,kcal,carbs_g,protein_g,fat_g,fiber_g,sodium_mg FROM daily_nutrition WHERE date BETWEEN ? AND ? ORDER BY date", (start, day))
    for r in daily:
        t = metrics.nutrition_targets(r["date"])
        r.update({"target_kcal": t["kcal"], "target_carbs_g": t["carbs_g"], "target_protein_g": t["protein_g"], "day_type": t["day_type"]})
    servings = db.rows("SELECT time,meal,food,amount,kcal,carbs_g,protein_g,fat_g FROM food_servings WHERE date=? ORDER BY id", (day,))
    row = db.one("SELECT nutrients FROM daily_nutrition WHERE date=?", (day,))
    macros = ("energy", "carbs", "net carbs", "protein", "fat", "alcohol", "water", "caffeine")
    all_nutrients = sorted(
        [{"name": k.rsplit(" (", 1)[0], "unit": k.rsplit("(", 1)[-1].rstrip(")") if "(" in k else "", "value": v}
         for k, v in json.loads(row["nutrients"] or "{}").items()
         if k.rsplit(" (", 1)[0].strip().lower() not in macros] if row else [], key=lambda x: x["name"].lower())
    return {"daily": daily, "micros": metrics.micro_status(day, day), "day_totals": next((r for r in daily if r["date"] == day), None),
            "servings": servings, "targets": metrics.nutrition_targets(day), "day": day, "all_nutrients": all_nutrients}


@app.delete("/api/nutrition/day-targets/{day}")
def day_targets_clear(day: str):
    metrics.clear_day_targets(day)
    return {"ok": True}


@app.get("/api/nutrition/goals")
def goals_get():
    t = metrics.nutrition_targets(db.today())
    return {"goals": metrics.goals_per_lb(), "defaults": metrics.goals_per_lb({**metrics.DEFAULT_GOALS}),
            "custom": bool(db.get_profile().get("nutrition_goals")), "weight_lb": t["weight_lb"]}


@app.put("/api/nutrition/goals")
def goals_put(body: dict = Body(...)):
    return {"goals": metrics.save_goals_per_lb(body)}


@app.delete("/api/nutrition/goals")
def goals_reset():
    metrics.reset_goals()
    return {"goals": metrics.goals_per_lb()}


@app.post("/api/nutrition/upload")
async def nutrition_upload(files: list[UploadFile] = File(...)):
    out = []
    from . import mynetdiary

    for f in files:
        try:
            raw = await f.read()
            if mynetdiary.looks_like(f.filename, raw):
                out.append(f"{f.filename}: " + mynetdiary.import_xls(data=raw))
                continue
            out.append(f"{f.filename}: " + cronometer.import_csv_text(raw.decode("utf-8", errors="replace")))
        except Exception as e:
            out.append(f"{f.filename}: error - {e}")
    db.log_sync("cronometer-csv", "ok", "; ".join(out))
    return {"results": out}


@app.post("/api/sync/{source}")
def sync(source: str, days: int = 3):
    try:
        if source == "garmin":
            return {"result": garmin_sync.sync(days)}
        if source == "cronometer":
            return {"result": cronometer.scan_watch_dir() or ["No new Cronometer CSVs in watch folder"]}
        if source == "cronometer-auto":
            return {"result": cronometer.auto_sync(days)}
    except Exception as e:
        _err(e)
    raise HTTPException(404, "unknown source")


@app.get("/api/profile")
def profile_get():
    return db.get_profile()


@app.put("/api/profile")
def profile_put(body: dict = Body(...)):
    import re

    for k in ("morning_time", "evening_time"):
        if k in body and body[k] and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(body[k])):
            raise HTTPException(400, f"{k} must be HH:MM (24-hour)")
    cur = db.get_profile()
    if body.get("weight_kg") is not None and abs(float(body["weight_kg"]) - float(cur.get("weight_kg") or 0)) > 0.01:
        body["weight_set_at"] = db.today()  # a weight typed in Settings beats older Garmin weigh-ins
    db.set_profile(body)
    if any(k in body and str(body[k]) != str(cur.get(k)) for k in metrics.THRESHOLD_KEYS):
        metrics.recompute_tss()  # thresholds changed: re-score all history consistently
    if "morning_time" in body or "evening_time" in body:
        jobs.reschedule()
    return db.get_profile()


@app.get("/api/schedule")
def schedule():
    m, e = jobs.report_times()
    return {"morning_time": m, "evening_time": e}


@app.get("/api/reports")
def reports(limit: int = 30):
    return db.rows("SELECT * FROM reports ORDER BY date DESC, kind LIMIT ?", (limit,))


@app.post("/api/reports/{kind}")
def report_now(kind: str, send: bool = False):
    try:
        r = coach.morning_brief() if kind == "morning" else coach.evening_report() if kind == "evening" else None
    except Exception as e:
        _err(e)
    if r is None:
        raise HTTPException(404, "kind must be morning or evening")
    if send:
        r["sent"] = notify.send_report(db.today(), kind)
    return r


@app.post("/api/notify/test")
def notify_test():
    ok = notify.send("Ironman Trainer", "Test notification - push is working.", tags="white_check_mark")
    return JSONResponse({"ok": ok}, status_code=200 if ok else 400)
