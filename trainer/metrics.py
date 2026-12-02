"""Training load (TSS, CTL/ATL/TSB), nutrition targets, and trend helpers."""
import json
from datetime import date, timedelta

from . import db

KG_PER_LB = 0.45359237
LB_PER_KG = 1 / KG_PER_LB
M_PER_MI = 1609.344
M_PER_YD = 0.9144
ML_PER_OZ = 29.5735

DAY_TYPES = ["rest", "easy", "moderate", "hard", "very_hard"]
DAY_TYPE_LABELS = {"rest": "Rest / recovery", "easy": "Easy", "moderate": "Moderate", "hard": "Hard", "very_hard": "Very hard / long"}
DEFAULT_GOALS = {  # stored per kg internally
    "carbs_g_per_kg": {"rest": 4.0, "easy": 5.0, "moderate": 6.5, "hard": 8.0, "very_hard": 10.0},
    "protein_g_per_kg": 2.0, "fat_min_g_per_kg": 0.8, "calorie_adjust_kcal": 0, "goal_weight_kg": None, "notes": "",
}


def goals() -> dict:
    g = db.get_profile().get("nutrition_goals") or {}
    out = {**DEFAULT_GOALS, **{k: v for k, v in g.items() if v is not None or k == "goal_weight_kg"}}
    out["carbs_g_per_kg"] = {**DEFAULT_GOALS["carbs_g_per_kg"], **(g.get("carbs_g_per_kg") or {})}
    return out


def goals_per_lb(g: dict | None = None) -> dict:
    g = g or goals()
    r = lambda v: round(v * KG_PER_LB, 2)
    return {"carbs_g_per_lb": {k: r(v) for k, v in g["carbs_g_per_kg"].items()}, "protein_g_per_lb": r(g["protein_g_per_kg"]),
            "fat_min_g_per_lb": r(g["fat_min_g_per_kg"]), "calorie_adjust_kcal": g["calorie_adjust_kcal"],
            "goal_weight_lb": round(g["goal_weight_kg"] * LB_PER_KG, 1) if g.get("goal_weight_kg") else None, "notes": g.get("notes") or ""}


def save_goals_per_lb(lb: dict):
    k = lambda v: round(float(v) * LB_PER_KG, 3)
    cur = goals()
    carbs = {d: k(v) for d, v in (lb.get("carbs_g_per_lb") or {}).items() if d in DAY_TYPES and v is not None}
    new = {
        "carbs_g_per_kg": {**cur["carbs_g_per_kg"], **carbs},
        "protein_g_per_kg": k(lb["protein_g_per_lb"]) if lb.get("protein_g_per_lb") is not None else cur["protein_g_per_kg"],
        "fat_min_g_per_kg": k(lb["fat_min_g_per_lb"]) if lb.get("fat_min_g_per_lb") is not None else cur["fat_min_g_per_kg"],
        "calorie_adjust_kcal": int(lb["calorie_adjust_kcal"]) if lb.get("calorie_adjust_kcal") is not None else cur["calorie_adjust_kcal"],
        "goal_weight_kg": round(float(lb["goal_weight_lb"]) * KG_PER_LB, 2) if lb.get("goal_weight_lb") else (None if "goal_weight_lb" in lb else cur.get("goal_weight_kg")),
        "notes": lb.get("notes", cur.get("notes") or ""),
    }
    db.set_profile({"nutrition_goals": new})
    return goals_per_lb()


def reset_goals():
    db.set_profile({"nutrition_goals": {}})


SPORT_KCAL_PER_HR = {"swim": 550, "bike": 650, "run": 800, "brick": 720, "strength": 350, "other": 400}
SPORT_DEFAULT_TSS_PER_HR = {"swim": 55, "bike": 60, "run": 70, "brick": 70, "strength": 40, "other": 40}

# (label, Cronometer name prefix, unit, male RDA, female RDA)
MICROS = [
    ("Sodium", "sodium", "mg", None, None),
    ("Potassium", "potassium", "mg", 3400, 2600),
    ("Magnesium", "magnesium", "mg", 420, 320),
    ("Calcium", "calcium", "mg", 1000, 1000),
    ("Iron", "iron", "mg", 8, 18),
    ("Zinc", "zinc", "mg", 11, 8),
    ("Vitamin D", "vitamin d", "IU", 600, 600),
    ("Vitamin B12", "b12", "µg", 2.4, 2.4),
    ("Vitamin C", "vitamin c", "mg", 90, 75),
    ("Folate", "folate", "µg", 400, 400),
    ("Omega-3", "omega-3", "g", 1.6, 1.1),
    ("Fiber", "fiber", "g", 38, 25),
]


def d2s(d: date) -> str:
    return d.isoformat()


def s2d(s: str) -> date:
    return date.fromisoformat(s[:10])


def estimate_tss(a: dict, p: dict) -> float:
    hours = (a.get("duration_s") or 0) / 3600
    if hours <= 0:
        return 0.0
    sport = a.get("sport")
    intensity = None
    power = a.get("np") or a.get("avg_power")
    if sport == "bike" and power and p.get("ftp_w"):
        intensity = power / float(p["ftp_w"])
    elif sport == "swim" and a.get("distance_m") and p.get("css_sec_per_100m"):
        pace = a["duration_s"] / (a["distance_m"] / 100)
        intensity = float(p["css_sec_per_100m"]) / pace
        return round(hours * min(intensity, 1.2) ** 3 * 100, 1)
    elif a.get("avg_hr") and p.get("threshold_hr"):
        intensity = a["avg_hr"] / float(p["threshold_hr"])
    if intensity:
        intensity = max(0.4, min(intensity, 1.2))
        return round(hours * intensity ** 2 * 100, 1)
    return round(hours * SPORT_DEFAULT_TSS_PER_HR.get(sport, 40), 1)


THRESHOLD_KEYS = ("ftp_w", "threshold_hr", "css_sec_per_100m", "run_threshold_pace_sec_per_km")


def recompute_tss() -> int:
    """Re-score every activity with the current thresholds so all history is on the same scale."""
    p = db.get_profile()
    changed = 0
    with db.db() as c:
        for a in c.execute("SELECT * FROM activities").fetchall():
            new = estimate_tss(dict(a), p)
            if abs((a["tss"] or 0) - new) > 0.05:
                c.execute("UPDATE activities SET tss=? WHERE id=?", (new, a["id"]))
                changed += 1
    return changed


def daily_tss(start: str, end: str, include_plan: bool = True) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in db.rows("SELECT date, SUM(tss) t FROM activities WHERE date BETWEEN ? AND ? GROUP BY date", (start, end)):
        out[r["date"]] = r["t"] or 0
    if include_plan:
        today = db.today()
        for r in db.rows(
            "SELECT date, SUM(target_tss) t FROM planned_workouts WHERE date BETWEEN ? AND ? AND date >= ? "
            "AND status IN ('planned') GROUP BY date",
            (start, end, today),
        ):
            if r["date"] > today or r["date"] not in out:
                out[r["date"]] = out.get(r["date"], 0) + (r["t"] or 0)
    return out


def fitness_series(days_back: int = 120, days_forward: int = 21) -> list[dict]:
    """CTL (42-day fitness), ATL (7-day fatigue), TSB (form). Future days use planned TSS."""
    first = db.one("SELECT MIN(date) d FROM activities")
    last_plan = db.one("SELECT MAX(date) d FROM planned_workouts WHERE status='planned'")
    plan_end = s2d(last_plan["d"]) if last_plan and last_plan["d"] else date.today()
    end = min(date.today() + timedelta(days=days_forward), max(plan_end, date.today()))
    view_start = date.today() - timedelta(days=days_back)
    start = min(view_start, s2d(first["d"])) if first and first["d"] else view_start
    start = max(start, view_start - timedelta(days=180))
    tss = daily_tss(d2s(start), d2s(end))
    from . import readiness as rd

    today = date.today()
    ready = rd.readiness_series(d2s(start), d2s(min(end, today)))
    ea = rd.energy_availability_series(d2s(start), d2s(min(end, today)))
    ctl = atl = atl_adj = 0.0
    out = []
    d = start
    while d <= end:
        ds = d2s(d)
        t = tss.get(ds, 0)
        tsb = ctl - atl            # standard form going into the day
        tsb_adj = ctl - atl_adj    # recovery-adjusted form going into the day
        r = ready.get(ds)
        m = rd.multiplier(r["z"] if r else None, ea.get(ds)) if d <= today else 1.0
        ctl += (t - ctl) / 42      # fitness: built from the work actually done
        atl += (t - atl) / 7
        atl_adj += (t * m - atl_adj) / 7
        if d >= view_start:
            out.append({"date": ds, "tss": round(t, 1), "ctl": round(ctl, 1), "atl": round(atl, 1), "tsb": round(tsb, 1),
                        "atl_adj": round(atl_adj, 1), "tsb_adj": round(tsb_adj, 1), "mult": m,
                        "readiness": r["score"] if r else None, "ea": ea.get(ds), "projected": d > today})
        d += timedelta(days=1)
    return out


SWIM_TYPES = ("lap_swimming", "open_water_swimming", "swimming")


def adjusted_active(day: str, garmin_active: float) -> dict:
    """Garmin's daily active calories, used as-is. Workouts sometimes reach Garmin before the watch's
    daily totals do, so never report less active burn than the day's synced workouts."""
    workouts_active = 0.0
    for a in db.rows("SELECT calories, raw FROM activities WHERE date=?", (day,)):
        raw = json.loads(a["raw"] or "{}")
        workouts_active += max(0.0, (a["calories"] or 0) - (raw.get("bmrCalories") or 0))
    active = max(garmin_active, workouts_active)
    return {"active": active, "swim_added": active - garmin_active}


def _burned_now(day: str, w: dict, active: float, full_day_resting: float) -> tuple[int, str | None]:
    """Calories burned so far *right now*. Garmin's server copy of today stops at the watch's last upload,
    so resting calories are projected from that point to the current time at Garmin's own resting rate."""
    from datetime import datetime

    raw = json.loads(w.get("raw") or "{}") if "raw" in w else {}
    if not raw:
        r = db.one("SELECT raw FROM wellness WHERE date=?", (day,))
        raw = json.loads((r or {}).get("raw") or "{}")
    summ = raw.get("summary") or {}
    chron = summ.get("wellnessChronology") or {}
    cal = summ.get("calories") or {}
    now = datetime.now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        start = datetime.fromisoformat(chron["startTimestampLocal"][:19])
        end = datetime.fromisoformat(chron["endTimestampLocal"][:19])
        rate = float(cal["burnedResting"]) / max(0.5, (end - start).total_seconds() / 3600)
    except (KeyError, TypeError, ValueError):
        end, rate = None, full_day_resting / 24
    # Show exactly what Garmin reports (no projection), plus when Garmin's data is from.
    return round(float(cal.get("burnedTotal") or w.get("total_kcal") or 0)), (end.strftime("%Y-%m-%dT%H:%M") if end else None)


def current_weight(p: dict) -> float:
    """Most recent of: a Garmin weigh-in, or the weight typed in Settings (whichever is newer)."""
    r = db.one("SELECT date, weight_kg FROM wellness WHERE weight_kg IS NOT NULL ORDER BY date DESC LIMIT 1")
    if r and not (p.get("weight_set_at") and p["weight_set_at"] >= r["date"] and p.get("weight_kg")):
        return float(r["weight_kg"])
    return float(p.get("weight_kg") or 75)


def bmr(p: dict, kg: float) -> float:
    s = 5 if (p.get("sex") or "male").lower().startswith("m") else -161
    return 10 * kg + 6.25 * float(p.get("height_cm") or 178) - 5 * float(p.get("age") or 30) + s


def day_training(day: str) -> dict:
    """Training for a day: actual if it happened, else planned."""
    acts = db.rows("SELECT sport, duration_s, tss, calories FROM activities WHERE date=?", (day,))
    plan = db.rows("SELECT sport, duration_min, target_tss, title, intensity FROM planned_workouts WHERE date=? AND status!='skipped'", (day,))
    if acts:
        return {
            "source": "actual",
            "minutes": sum((a["duration_s"] or 0) for a in acts) / 60,
            "tss": sum(a["tss"] or 0 for a in acts),
            "kcal": sum(a["calories"] or 0 for a in acts) or None,
            "sessions": [{"sport": a["sport"], "minutes": (a["duration_s"] or 0) / 60} for a in acts],
            "longest_min": max((a["duration_s"] or 0) / 60 for a in acts),
        }
    return {
        "source": "planned",
        "minutes": sum(w["duration_min"] or 0 for w in plan),
        "tss": sum(w["target_tss"] or 0 for w in plan),
        "kcal": sum((w["duration_min"] or 0) / 60 * SPORT_KCAL_PER_HR.get(w["sport"], 400) for w in plan) or 0,
        "sessions": [{"sport": w["sport"], "minutes": w["duration_min"] or 0} for w in plan],
        "longest_min": max([w["duration_min"] or 0 for w in plan] or [0]),
    }


def _day_key(tr: dict) -> str:
    tss, minutes = tr["tss"], tr["minutes"]
    if minutes < 20:
        return "rest"
    if tss < 60:
        return "easy"
    if tss < 120:
        return "moderate"
    if tss < 200:
        return "hard"
    return "very_hard"


def _preload(day: str, p: dict) -> dict | None:
    """Carb-load the day before a long or hard session (and before race day): the day before a
    'very hard' / 2.5 h+ session eats at least at the 'hard' level; before a 'hard' one, at least 'moderate'."""
    tomorrow = d2s(s2d(day) + timedelta(days=1))
    if p.get("race_date") == tomorrow:
        return {"key": "very_hard", "tomorrow": tomorrow, "why": "race day"}
    tr = day_training(tomorrow)
    tkey = _day_key(tr)
    if tkey == "very_hard" or tr["longest_min"] >= 150:
        need = "hard"
    elif tkey == "hard":
        need = "moderate"
    else:
        return None
    from . import plan_view

    ws = db.rows("SELECT * FROM planned_workouts WHERE date=? AND sport!='rest' ORDER BY duration_min DESC", (tomorrow,))
    label = plan_view.display(ws[0], p)["display_title"] if ws else "a hard session"
    return {"key": need, "tomorrow": tomorrow, "why": f"{label} ({round(tr['longest_min'])} min)" if ws else label}


def _postload(day: str) -> dict | None:
    """Refuel the day after a long or hard session: after a 'very hard' / 2.5 h+ day eat at least at the
    'hard' carb level, after a 'hard' day at least 'moderate' (glycogen takes ~24-48 h to restore)."""
    yesterday = d2s(s2d(day) - timedelta(days=1))
    tr = day_training(yesterday)
    if _day_key(tr) == "very_hard" or tr["longest_min"] >= 150:
        need = "hard"
    elif _day_key(tr) == "hard":
        need = "moderate"
    else:
        return None
    a = db.one("SELECT name, duration_s FROM activities WHERE date=? ORDER BY duration_s DESC LIMIT 1", (yesterday,))
    label = f"{a['name']} ({round((a['duration_s'] or 0) / 60)} min)" if a else "yesterday's big session"
    return {"key": need, "yesterday": yesterday, "why": label}


def _typical_neat(day: str) -> float:
    """Typical non-workout active calories per day (walking, daily life) over the previous 14 full days."""
    vals = []
    for r in db.rows("SELECT date, active_kcal FROM wellness WHERE date < ? AND date >= ? AND active_kcal IS NOT NULL",
                     (day, d2s(s2d(day) - timedelta(days=14)))):
        wk = sum(max(0.0, (a["calories"] or 0) - (json.loads(a["raw"] or "{}").get("bmrCalories") or 0))
                 for a in db.rows("SELECT calories, raw FROM activities WHERE date=?", (r["date"],)))
        vals.append(max(0.0, r["active_kcal"] - wk))
    vals.sort()
    return vals[len(vals) // 2] if vals else 300.0


def set_day_targets(day: str, kcal, carbs_g, protein_g, fat_g, reason: str, source: str = "coach"):
    """The coach's targets for one day. Calories are stored as an offset from the day's projected burn,
    so the target keeps tracking what you actually burn as Garmin syncs through the day."""
    macro_kcal = 4 * (carbs_g + protein_g) + 9 * fat_g
    if not kcal or abs(kcal - macro_kcal) > 0.08 * macro_kcal:
        kcal = macro_kcal
    burn_target = _formula_targets(day)["burn_target"]
    db.execute("INSERT OR REPLACE INTO day_targets(date,kcal,carbs_g,protein_g,fat_g,reason,source,kcal_offset) VALUES (?,?,?,?,?,?,?,?)",
               (day, round(kcal), round(carbs_g), round(protein_g), round(fat_g), reason, source, round(kcal - burn_target)))


def clear_day_targets(day: str):
    db.execute("DELETE FROM day_targets WHERE date=?", (day,))


def nutrition_targets(day: str, formula_only: bool = False) -> dict:
    t = _formula_targets(day)
    if formula_only:
        return t
    o = db.one("SELECT * FROM day_targets WHERE date=?", (day,))
    if o:
        t["formula"] = {k: t[k] for k in ("kcal", "carbs_g", "protein_g", "fat_g")}
        # Coach intent = "burn + offset". Never below projected burn (which already includes any deliberate deficit goal).
        offset = o["kcal_offset"] if o["kcal_offset"] is not None else (o["kcal"] - t["burn_target"])
        offset = max(0.0, offset)
        carbs, protein = float(o["carbs_g"]), float(o["protein_g"])
        fat_min = goals()["fat_min_g_per_kg"] * t["weight_kg"]
        fat = max(fat_min, (t["burn_target"] + offset - 4 * (carbs + protein)) / 9)
        kcal = 4 * (carbs + protein) + 9 * fat
        t.update({"kcal": round(kcal), "carbs_g": round(carbs), "protein_g": round(protein), "fat_g": round(fat)})
        t["coach_set"] = {"reason": o["reason"], "at": o["created_at"], "source": o["source"], "offset": round(offset),
                          "projected_burn": round(t["burn_target"])}
        t["day_type"] = t["day_type"] + " · set by coach"
        if t["weight_kg"]:
            t["carbs_g_per_lb"] = round(t["carbs_g"] / (t["weight_kg"] * LB_PER_KG), 2)
    return t


def _formula_targets(day: str) -> dict:
    p = db.get_profile()
    g = goals()
    kg = current_weight(p)
    tr = day_training(day)
    tss, minutes = tr["tss"], tr["minutes"]
    key = _day_key(tr)
    pre = _preload(day, p)
    post = _postload(day)
    preload = postload = None
    if pre and DAY_TYPES.index(pre["key"]) > DAY_TYPES.index(key):
        preload = {"for": pre["why"], "date": pre["tomorrow"], "from_key": key, "to_key": pre["key"],
                   "extra_carbs_g": round((g["carbs_g_per_kg"][pre["key"]] - g["carbs_g_per_kg"][key]) * kg)}
    if post and DAY_TYPES.index(post["key"]) > DAY_TYPES.index(key):
        postload = {"for": post["why"], "date": post["yesterday"], "from_key": key, "to_key": post["key"],
                    "extra_carbs_g": round((g["carbs_g_per_kg"][post["key"]] - g["carbs_g_per_kg"][key]) * kg)}
    for extra in (preload, postload):
        if extra and DAY_TYPES.index(extra["to_key"]) > DAY_TYPES.index(key):
            key = extra["to_key"]
    cpk = g["carbs_g_per_kg"][key]
    carbs = cpk * kg
    protein = g["protein_g_per_kg"] * kg
    base_bmr, bmr_src = bmr(p, kg), "formula"
    rest = db.one("SELECT total_kcal - active_kcal AS r FROM wellness WHERE date < ? AND total_kcal IS NOT NULL AND active_kcal IS NOT NULL "
                  "ORDER BY date DESC LIMIT 1", (day,))
    if rest and rest["r"] and 1000 <= rest["r"] <= 3500:  # Garmin's own resting burn from the last full day
        base_bmr, bmr_src = float(rest["r"]), "garmin"
    w = db.one("SELECT active_kcal, total_kcal FROM wellness WHERE date=?", (day,))
    garmin_active = w["active_kcal"] if w and w["active_kcal"] is not None else None
    if garmin_active is not None:
        adj = adjusted_active(day, garmin_active)
        # Garmin's active calories already include workouts done so far; add only sessions still to come.
        remaining = 0.0
        if day >= db.today():
            for pw in db.rows("SELECT sport, duration_min FROM planned_workouts WHERE date=? AND status='planned' AND sport!='rest'", (day,)):
                # active (above-resting) burn only: resting is already counted for the whole day
                remaining += (pw["duration_min"] or 0) / 60 * max(0, SPORT_KCAL_PER_HR.get(pw["sport"], 400) - base_bmr / 24)
        live = day == db.today()
        rest_of_day = 0.0
        if live:  # everyday movement you haven't done yet today (from your last 14 days)
            from datetime import datetime

            workouts_today = sum(max(0.0, (a["calories"] or 0) - (json.loads(a["raw"] or "{}").get("bmrCalories") or 0))
                                 for a in db.rows("SELECT calories, raw FROM activities WHERE date=?", (day,)))
            neat_so_far = max(0.0, garmin_active - workouts_today)
            hour = datetime.now().hour
            rest_of_day = max(0.0, _typical_neat(day) - neat_so_far) * (1.0 if hour < 21 else 0.3)
        maintenance = base_bmr + adj["active"] + remaining + rest_of_day
        burned_now, data_through = None, None
        if live and w["total_kcal"]:
            burned_now, data_through = _burned_now(day, w, adj["active"], base_bmr)
        kcal_source = {"method": "garmin", "bmr": round(base_bmr), "bmr_source": bmr_src, "active": round(adj["active"]),
                       "garmin_active": round(garmin_active), "swim_added": round(adj["swim_added"]), "planned_remaining": round(remaining),
                       "live": live, "data_through": data_through, "garmin_total_so_far": burned_now,
                       "rest_of_day": round(rest_of_day), "projected_burn": round(maintenance)}
    else:
        maintenance = base_bmr * 1.35 + (tr["kcal"] or 0)
        kcal_source = {"method": "estimate", "bmr": round(base_bmr), "bmr_source": bmr_src, "daily_activity": round(base_bmr * 0.35), "training": round(tr["kcal"] or 0),
                       "projected_burn": round(maintenance)}
    kcal_source["adjust"] = g["calorie_adjust_kcal"] or 0
    burn_target = maintenance + (g["calorie_adjust_kcal"] or 0)
    fat = max(g["fat_min_g_per_kg"] * kg, (burn_target - 4 * (carbs + protein)) / 9)
    kcal = 4 * (carbs + protein) + 9 * fat
    # Calories follow what you burn; they only go above that when extra carbs are needed (e.g. carb-loading).
    kcal_source["carb_extra_kcal"] = max(0, round(kcal - burn_target))
    if preload:
        kcal_source["preload"] = preload
    if postload:
        kcal_source["postload"] = postload
    sodium = 2300 + 600 * (minutes / 60)
    fluid_l = 2.7 + 0.7 * (minutes / 60)
    fueling = []
    if tr["longest_min"] >= 150:
        fueling.append("Long session: 75-90 g carbs/hour (glucose + fructose), 500-800 mg sodium/hour, 16-24 oz fluid/hour.")
    elif tr["longest_min"] >= 75:
        fueling.append("Session over 75 min: 40-60 g carbs/hour plus electrolytes.")
    if tss >= 120:
        fueling.append("Pre-session meal with 0.5-1.8 g/lb carbs 2-4 h before; 20-40 g protein + 0.5 g/lb carbs within an hour after.")
    if preload:
        fueling.insert(0, f"Fueling for tomorrow's {preload['for']}: about {round(carbs)} g carbs today (+{preload['extra_carbs_g']} g). "
                          "Spread them across meals, and keep dinner lower in fat and fiber so it digests easily.")
    elif postload:
        fueling.insert(0, f"Refueling after yesterday's {postload['for']}: about {round(carbs)} g carbs today to restore glycogen.")
    elif minutes < 20:
        fueling.append("Rest day: keep protein high, carbs moderate, prioritise vegetables and micronutrients.")
    if g["calorie_adjust_kcal"]:
        fueling.append(f"Custom calorie adjustment: {g['calorie_adjust_kcal']:+d} kcal/day.")
    return {
        "date": day, "day_type": DAY_TYPE_LABELS[key] + (" · fueling for tomorrow" if preload else " · refuel day" if postload else ""),
        "day_type_key": key, "preload": preload, "postload": postload, "training": tr, "burn_target": burn_target,
        "weight_kg": round(kg, 1), "weight_lb": round(kg * LB_PER_KG, 1),
        "kcal": round(kcal), "carbs_g": round(carbs), "protein_g": round(protein), "fat_g": round(fat),
        "carbs_g_per_kg": cpk, "carbs_g_per_lb": round(cpk * KG_PER_LB, 2), "sodium_mg": int(round(sodium, -1)),
        "fluid_l": round(fluid_l, 1), "fluid_oz": int(round(fluid_l * 1000 / ML_PER_OZ, -1)), "fueling": fueling,
        "custom_goals": bool(db.get_profile().get("nutrition_goals")), "kcal_source": kcal_source,
    }


def micro_status(day_from: str, day_to: str) -> list[dict]:
    p = db.get_profile()
    female = not (p.get("sex") or "male").lower().startswith("m")
    days = db.rows("SELECT date, nutrients FROM daily_nutrition WHERE date BETWEEN ? AND ?", (day_from, day_to))
    if not days:
        return []
    totals: dict[str, float] = {}
    for d in days:
        for k, v in json.loads(d["nutrients"] or "{}").items():
            totals[k] = totals.get(k, 0) + v
    n = len(days)
    out = []
    for label, prefix, unit, m, f in MICROS:
        key = next((k for k in totals if k.lower().startswith(prefix)), None)
        avg = totals[key] / n if key else None
        target = f if female else m
        if label == "Sodium":
            target = nutrition_targets(day_to)["sodium_mg"]
        out.append({"name": label, "unit": (key.split("(")[-1].rstrip(")") if key else unit), "avg": round(avg, 1) if avg is not None else None,
                    "target": target, "pct": round(100 * avg / target) if (avg is not None and target) else None})
    return out


def match_plan_to_activities(start: str, end: str):
    """Mark planned workouts completed when a matching activity exists; past unmatched ones as missed."""
    today = db.today()
    with db.db() as c:
        used = {r[0] for r in c.execute("SELECT activity_id FROM planned_workouts WHERE activity_id IS NOT NULL")}
        for w in c.execute("SELECT * FROM planned_workouts WHERE date BETWEEN ? AND ? AND status IN ('planned','missed') AND sport!='rest'", (start, end)).fetchall():
            sports = {"brick": ("bike", "run", "brick")}.get(w["sport"], (w["sport"],))
            act = None
            for a in c.execute("SELECT id, sport FROM activities WHERE date=? ORDER BY duration_s DESC", (w["date"],)).fetchall():
                if a["id"] not in used and a["sport"] in sports:
                    act = a
                    break
            if act:
                used.add(act["id"])
                c.execute("UPDATE planned_workouts SET status='completed', activity_id=? WHERE id=?", (act["id"], w["id"]))
            elif w["date"] < today:
                c.execute("UPDATE planned_workouts SET status='missed' WHERE id=?", (w["id"],))


def weekly_volume(weeks: int = 16) -> list[dict]:
    start = date.today() - timedelta(days=date.today().weekday()) - timedelta(weeks=weeks - 1)
    rs = db.rows("SELECT date, sport, duration_s, distance_m, tss FROM activities WHERE date >= ?", (d2s(start),))
    out = {}
    for i in range(weeks):
        wk = d2s(start + timedelta(weeks=i))
        out[wk] = {"week": wk, "swim": 0, "bike": 0, "run": 0, "strength": 0, "other": 0, "tss": 0,
                   "swim_km": 0, "bike_km": 0, "run_km": 0, "strength_sessions": 0}
    for r in rs:
        d = s2d(r["date"])
        wk = d2s(d - timedelta(days=d.weekday()))
        if wk not in out:
            continue
        sp = r["sport"] if r["sport"] in ("swim", "bike", "run", "strength") else ("bike" if r["sport"] == "brick" else "other")
        out[wk][sp] += (r["duration_s"] or 0) / 3600
        out[wk]["tss"] += r["tss"] or 0
        if sp == "strength":
            out[wk]["strength_sessions"] += 1
        if sp in ("swim", "bike", "run"):
            out[wk][f"{sp}_km"] += (r["distance_m"] or 0) / 1000  # exact; round only for display
    for r in db.rows("SELECT date, vo2max_run, vo2max_bike FROM wellness WHERE date >= ? AND (vo2max_run IS NOT NULL OR vo2max_bike IS NOT NULL) ORDER BY date", (d2s(start),)):
        d = s2d(r["date"])
        wk = d2s(d - timedelta(days=d.weekday()))
        if wk in out:  # latest value of the week wins (rows are in date order)
            if r["vo2max_run"]:
                out[wk]["vo2max_run"] = r["vo2max_run"]
            if r["vo2max_bike"]:
                out[wk]["vo2max_bike"] = r["vo2max_bike"]
    for v in out.values():
        for k in ("swim", "bike", "run", "strength", "other", "tss"):
            v[k] = round(v[k], 2)
        for k in ("swim_km", "bike_km", "run_km"):
            v[k] = round(v[k], 4)
    return list(out.values())


def compliance(days: int = 28) -> dict:
    start = d2s(date.today() - timedelta(days=days))
    rs = db.rows("SELECT status, COUNT(*) n FROM planned_workouts WHERE date BETWEEN ? AND ? AND date < ? AND sport!='rest' GROUP BY status",
                 (start, db.today(), db.today()))
    c = {r["status"]: r["n"] for r in rs}
    done, total = c.get("completed", 0), sum(v for k, v in c.items() if k != "planned") or 0
    return {"completed": done, "missed": c.get("missed", 0), "skipped": c.get("skipped", 0),
            "pct": round(100 * done / total) if total else None}


def baseline(field: str, day: str, n: int = 28) -> float | None:
    start = d2s(s2d(day) - timedelta(days=n))
    r = db.one(f"SELECT AVG({field}) v FROM wellness WHERE date BETWEEN ? AND ? AND {field} IS NOT NULL", (start, day))
    return round(r["v"], 1) if r and r["v"] is not None else None


def recovery_flags(day: str) -> list[str]:
    """Simple rule-based warnings used by both the rules engine and Claude's context."""
    w = db.one("SELECT * FROM wellness WHERE date=?", (day,)) or {}
    flags = []
    hrv_b, rhr_b = baseline("hrv", day), baseline("resting_hr", day)
    if w.get("hrv") and hrv_b and w["hrv"] < 0.9 * hrv_b:
        flags.append(f"HRV {w['hrv']:.0f} ms is >10% below your 4-week average ({hrv_b:.0f}).")
    if w.get("resting_hr") and rhr_b and w["resting_hr"] > rhr_b + 5:
        flags.append(f"Resting HR {w['resting_hr']:.0f} is 5+ bpm above baseline ({rhr_b:.0f}).")
    if w.get("sleep_hours") and w["sleep_hours"] < 6.5:
        flags.append(f"Only {w['sleep_hours']:.1f} h sleep.")
    series = [f for f in fitness_series(days_back=max(2, (date.today() - s2d(day)).days + 2), days_forward=0) if f["date"] <= day]
    if series and series[-1]["tsb_adj"] < -30:
        flags.append(f"Recovery-adjusted form is {series[-1]['tsb_adj']:.0f}: high accumulated fatigue.")
    if series and series[-1]["readiness"] is not None and series[-1]["readiness"] < 35:
        flags.append(f"Readiness {series[-1]['readiness']}/100: sleep/HRV/resting HR are well below your normal.")
    low_ea = [f for f in series[-3:] if f["ea"] is not None and f["ea"] < 30]
    if low_ea:
        f = low_ea[-1]
        flags.append(f"Low energy availability on {f['date'][5:]}: {f['ea']:.0f} kcal/kg fat-free mass (aim for 40+ in heavy training).")
    return flags
