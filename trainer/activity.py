"""Per-activity and per-planned-workout detail: all the numbers (US units) plus insights."""
import json
import re

from . import db, metrics
from .config import has_claude

M_PER_MI, M_PER_YD = metrics.M_PER_MI, metrics.M_PER_YD
FT_PER_M = 3.28084

# % of lactate-threshold HR, % FTP, run pace × threshold pace, swim sec/100 offset from CSS
INTENSITY_TARGETS = {
    "recovery": {"hr": (0, 81), "power": (0, 55), "pace": (1.25, 1.40), "swim": (15, 25)},
    "technique": {"hr": (0, 85), "power": (0, 60), "pace": (1.20, 1.35), "swim": (10, 20)},
    "endurance": {"hr": (81, 89), "power": (56, 75), "pace": (1.15, 1.25), "swim": (8, 12)},
    "race_pace": {"hr": (84, 91), "power": (68, 78), "pace": (1.08, 1.15), "swim": (4, 8)},
    "tempo": {"hr": (90, 93), "power": (76, 90), "pace": (1.06, 1.12), "swim": (3, 6)},
    "threshold": {"hr": (94, 99), "power": (91, 105), "pace": (0.98, 1.03), "swim": (-2, 2)},
    "vo2": {"hr": (100, 106), "power": (106, 120), "pace": (0.92, 0.97), "swim": (-6, -2)},
    "mixed": {"hr": (81, 99), "power": (56, 105), "pace": (0.98, 1.25), "swim": (-2, 12)},
}


def _pace(sec: float | None) -> str | None:
    if not sec or sec <= 0:
        return None
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def _fmt_dur(sec: float | None) -> str | None:
    if not sec:
        return None
    sec = int(round(sec))
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _humanize(msg: str | None) -> str | None:
    if not msg:
        return None
    return re.sub(r"_\d+$", "", msg).replace("_", " ").capitalize()


def _hr_zone(pct: float) -> str:
    for lim, name in ((81, "Zone 1 (recovery)"), (90, "Zone 2 (aerobic)"), (94, "Zone 3 (tempo)"), (100, "Zone 4 (threshold)")):
        if pct < lim:
            return name
    return "Zone 5 (VO2max)"


def _stats(a: dict, raw: dict, sport: str) -> list[dict]:
    """Ordered list of {label, value} with only the fields this activity actually has."""
    out = []

    def add(label, value, unit=""):
        if value not in (None, "", 0) or label in ("Avg HR",):
            if value not in (None, ""):
                out.append({"label": label, "value": f"{value}{(' ' + unit) if unit else ''}"})

    if sport == "strength":  # strength is logged by total session time
        add("Duration", _fmt_dur(raw.get("elapsedDuration") or raw.get("duration") or a.get("duration_s")))
    else:
        add("Duration", _fmt_dur(raw.get("movingDuration") or a.get("duration_s")))
    if sport != "strength" and raw.get("elapsedDuration") and raw.get("movingDuration") and raw["elapsedDuration"] - raw["movingDuration"] > 60:
        add("Elapsed", _fmt_dur(raw["elapsedDuration"]))
    if sport != "strength":
        dist = a.get("distance_m") or 0
        if sport == "swim" and dist:
            add("Distance", f"{round(dist / M_PER_YD):,}", "yd")
        elif dist:
            add("Distance", round(dist / M_PER_MI, 2), "mi")
    spd = raw.get("averageSpeed")
    if sport == "run" and spd:
        add("Avg pace", _pace(M_PER_MI / spd), "/mi")
        if raw.get("avgGradeAdjustedSpeed"):
            add("Grade-adjusted pace", _pace(M_PER_MI / raw["avgGradeAdjustedSpeed"]), "/mi")
        if raw.get("fastestSplit_1609"):
            add("Fastest mile", _fmt_dur(raw["fastestSplit_1609"]))
    elif sport == "bike" and spd:
        add("Avg speed", round(spd * 2.23694, 1), "mph")
        if raw.get("maxSpeed"):
            add("Max speed", round(raw["maxSpeed"] * 2.23694, 1), "mph")
    elif sport == "swim" and spd:
        add("Avg pace", _pace(100 * M_PER_YD / spd), "/100 yd")
    add("Avg HR", round(a["avg_hr"]) if a.get("avg_hr") else None, "bpm")
    add("Max HR", round(a["max_hr"]) if a.get("max_hr") else None, "bpm")
    if sport in ("bike", "run"):
        add("Avg power", round(raw["avgPower"]) if raw.get("avgPower") else None, "W")
        add("Normalized power", round(raw["normPower"]) if raw.get("normPower") else None, "W")
        add("Max power", round(raw["maxPower"]) if raw.get("maxPower") else None, "W")
    if sport == "bike":
        add("Intensity factor", round(raw["intensityFactor"], 2) if raw.get("intensityFactor") else None)
        add("Best 20 min", round(raw["max20MinPower"]) if raw.get("max20MinPower") else None, "W")
        add("Avg cadence", round(raw["averageBikingCadenceInRevPerMinute"]) if raw.get("averageBikingCadenceInRevPerMinute") else None, "rpm")
    if sport == "run":
        add("Avg cadence", round(raw["averageRunningCadenceInStepsPerMinute"]) if raw.get("averageRunningCadenceInStepsPerMinute") else None, "spm")
        add("Stride length", round(raw["avgStrideLength"] / 2.54, 1) if raw.get("avgStrideLength") else None, "in")
        add("Ground contact", round(raw["avgGroundContactTime"]) if raw.get("avgGroundContactTime") else None, "ms")
        add("Vertical oscillation", round(raw["avgVerticalOscillation"] / 2.54, 1) if raw.get("avgVerticalOscillation") else None, "in")
        add("Vertical ratio", round(raw["avgVerticalRatio"], 1) if raw.get("avgVerticalRatio") else None, "%")
    if sport in ("bike", "run") and raw.get("elevationGain"):
        add("Elevation gain", round(raw["elevationGain"] * FT_PER_M), "ft")
    if sport == "swim":
        add("SWOLF", round(raw["averageSwolf"]) if raw.get("averageSwolf") else None)
        add("Strokes / length", round(raw["avgStrokes"], 1) if raw.get("avgStrokes") else None)
        add("Stroke rate", round(raw["averageSwimCadenceInStrokesPerMinute"]) if raw.get("averageSwimCadenceInStrokesPerMinute") else None, "spm")
        add("Lengths", raw.get("activeLengths"))
        if raw.get("poolLength"):
            pl = raw["poolLength"] / 100
            add("Pool", f"{round(pl / M_PER_YD)} yd" if abs(pl / M_PER_YD - round(pl / M_PER_YD)) < 0.05 else f"{round(pl)} m")
    if sport == "strength":
        add("Sets", raw.get("totalSets") or raw.get("activeSets"))
        add("Reps", raw.get("totalReps"))
    add("Calories", round(a["calories"]) if a.get("calories") else None, "kcal")
    add("Training stress (TSS)", round(a["tss"]) if a.get("tss") else None)
    add("Garmin training load", round(raw["activityTrainingLoad"]) if raw.get("activityTrainingLoad") else None)
    add("Aerobic effect", round(raw["aerobicTrainingEffect"], 1) if raw.get("aerobicTrainingEffect") is not None else None, "/ 5")
    add("Anaerobic effect", round(raw["anaerobicTrainingEffect"], 1) if raw.get("anaerobicTrainingEffect") else None, "/ 5")
    add("Avg breathing rate", round(raw["avgRespirationRate"]) if raw.get("avgRespirationRate") else None, "brpm")
    add("Body Battery", f"{raw['differenceBodyBattery']:+d}" if isinstance(raw.get("differenceBodyBattery"), int) else None)
    add("Laps", raw.get("lapCount") if (raw.get("lapCount") or 0) > 1 else None)
    return out


def _zones(raw: dict, prefix: str, n: int) -> list[float] | None:
    z = [raw.get(f"{prefix}_{i}") or 0 for i in range(1, n + 1)]
    return z if sum(z) > 0 else None


def _power_curve(raw: dict) -> list[dict] | None:
    pts = [(5, "5 s"), (60, "1 min"), (300, "5 min"), (1200, "20 min"), (1800, "30 min")]
    out = [{"label": l, "watts": round(raw[f"maxAvgPower_{s}"])} for s, l in pts if raw.get(f"maxAvgPower_{s}")]
    return out or None


def _insights(a: dict, raw: dict, sport: str, plan: dict | None, p: dict) -> list[str]:
    tips = []
    dur_min = ((raw.get("elapsedDuration") if sport == "strength" else raw.get("movingDuration")) or a.get("duration_s") or 0) / 60
    if plan:
        pd = plan.get("duration_min") or 0
        if pd:
            pct = round(100 * dur_min / pd)
            tips.append(f"Planned **{plan['title']}** ({round(pd)} min, {plan['intensity']}). You did {round(dur_min)} min, **{pct}%** of the planned time.")
        hz = _zones(raw, "hrTimeInZone", 5)
        if hz and plan.get("intensity") in ("recovery", "endurance", "technique"):
            hard = 100 * sum(hz[2:]) / sum(hz)
            if hard > 25:
                tips.append(f"This was meant to be easy, but **{round(hard)}%** of the time was in HR zone 3 or higher. Keeping easy days easy protects the quality of your hard days.")
            else:
                tips.append(f"Intensity matched the plan: **{round(100 - hard)}%** of the time was in zones 1-2.")
    elif sport != "strength":
        tips.append("This session wasn't in your plan. It still counts toward your training load and recovery.")
    if a.get("avg_hr") and p.get("threshold_hr") and sport in ("run", "bike"):
        pct = 100 * a["avg_hr"] / float(p["threshold_hr"])
        tips.append(f"Average HR was **{round(pct)}%** of your threshold HR ({round(a['avg_hr'])} vs {p['threshold_hr']} bpm), which is **{_hr_zone(pct)}** on average.")
    if sport == "bike" and raw.get("normPower") and p.get("ftp_w"):
        ifac = raw["normPower"] / float(p["ftp_w"])
        label = "recovery" if ifac < 0.56 else "endurance" if ifac < 0.76 else "tempo / Ironman race effort" if ifac < 0.88 else "sweet spot" if ifac < 0.95 else "threshold" if ifac < 1.05 else "above threshold"
        tips.append(f"Normalized power {round(raw['normPower'])} W is **{round(ifac * 100)}% of FTP** ({label}). Ironman bike pacing for most athletes is about 68-78% of FTP.")
    if sport == "run" and raw.get("averageSpeed") and p.get("run_threshold_pace_sec_per_km"):
        pace_mi = metrics.M_PER_MI / raw["averageSpeed"]
        thr_mi = float(p["run_threshold_pace_sec_per_km"]) * metrics.M_PER_MI / 1000
        tips.append(f"Average pace {_pace(pace_mi)}/mi is **{round(100 * pace_mi / thr_mi)}%** of your threshold pace time ({_pace(thr_mi)}/mi); Ironman run pace is usually about 110-118%.")
        cad = raw.get("averageRunningCadenceInStepsPerMinute")
        if cad and cad < 165:
            tips.append(f"Cadence averaged {round(cad)} spm. Slightly quicker, shorter steps (170-180) usually cut impact and help late in an Ironman run.")
    if sport == "swim" and raw.get("averageSpeed") and p.get("css_sec_per_100m"):
        pace_yd = 100 * M_PER_YD / raw["averageSpeed"]
        css_yd = float(p["css_sec_per_100m"]) * M_PER_YD
        tips.append(f"Average pace {_pace(pace_yd)}/100 yd vs CSS {_pace(css_yd)}: **{'+' if pace_yd >= css_yd else '−'}{_pace(abs(pace_yd - css_yd))}** per 100 yd.")
    eff = _humanize(raw.get("aerobicTrainingEffectMessage"))
    if eff:
        ae, an = raw.get("aerobicTrainingEffect"), raw.get("anaerobicTrainingEffect")
        tips.append(f"Garmin's training effect: **{eff}** (aerobic {round(ae, 1) if ae is not None else '–'}, anaerobic {round(an, 1) if an is not None else '–'}).")
    if isinstance(raw.get("differenceBodyBattery"), int) and raw["differenceBodyBattery"] <= -20:
        tips.append(f"This session used **{-raw['differenceBodyBattery']}** Body Battery. Prioritise carbs, protein and sleep tonight.")
    if dur_min >= 75 and sport in ("bike", "run"):
        tips.append(f"At {round(dur_min)} min, aim for 60-90 g carbs/hour during sessions like this (about {round(dur_min / 60 * 75)} g total) and 16-24 oz fluid/hour.")
    return tips


def activity_detail(aid: str) -> dict | None:
    a = db.one("SELECT * FROM activities WHERE id=?", (aid,))
    if not a:
        return None
    raw = json.loads(a.pop("raw") or "{}")
    p = db.get_profile()
    sport = a["sport"]
    plan = db.one("SELECT * FROM planned_workouts WHERE activity_id=?", (aid,))
    ins = db.one("SELECT content, created_at FROM activity_insights WHERE activity_id=?", (aid,))
    return {
        "activity": {k: a[k] for k in ("id", "date", "start_time", "sport", "name", "duration_s", "distance_m", "tss")},
        "type": (raw.get("activityType") or {}).get("typeKey"),
        "location": raw.get("locationName"),
        "stats": _stats(a, raw, sport),
        "hr_zones": _zones(raw, "hrTimeInZone", 5),
        "power_zones": _zones(raw, "powerTimeInZone", 7 if sport == "bike" else 5) if sport in ("bike", "run") else None,
        "power_curve": _power_curve(raw) if sport == "bike" else None,
        "plan": plan,
        "insights": _insights(a, raw, sport, plan, p),
        "coach": ins,
        "can_ask_coach": has_claude(),
    }


def workout_detail(wid: int) -> dict | None:
    w = db.one("SELECT * FROM planned_workouts WHERE id=?", (wid,))
    if not w:
        return None
    p = db.get_profile()
    t = INTENSITY_TARGETS.get(w["intensity"] or "", None)
    targets = []
    if t and w["sport"] != "rest":
        if p.get("threshold_hr") and w["sport"] in ("run", "bike", "brick", "swim"):
            lo, hi = t["hr"]
            thr = float(p["threshold_hr"])
            targets.append({"label": "Heart rate", "value": f"{'under ' + str(round(thr * hi / 100)) if not lo else str(round(thr * lo / 100)) + '-' + str(round(thr * hi / 100))} bpm"})
        if p.get("ftp_w") and w["sport"] in ("bike", "brick"):
            lo, hi = t["power"]
            ftp = float(p["ftp_w"])
            targets.append({"label": "Power", "value": f"{'under ' + str(round(ftp * hi / 100)) if not lo else str(round(ftp * lo / 100)) + '-' + str(round(ftp * hi / 100))} W"})
        if p.get("run_threshold_pace_sec_per_km") and w["sport"] in ("run", "brick"):
            thr_mi = float(p["run_threshold_pace_sec_per_km"]) * M_PER_MI / 1000
            lo, hi = t["pace"]
            targets.append({"label": "Run pace", "value": f"{_pace(thr_mi * lo)}-{_pace(thr_mi * hi)} /mi"})
        if p.get("css_sec_per_100m") and w["sport"] == "swim":
            css = float(p["css_sec_per_100m"]) * M_PER_YD
            lo, hi = t["swim"]
            targets.append({"label": "Swim pace", "value": f"{_pace(css + lo)}-{_pace(css + hi)} /100 yd"})
    dur = w["duration_min"] or 0
    fuel = []
    if w["sport"] not in ("rest", "strength") and dur:
        kcal = round(dur / 60 * metrics.SPORT_KCAL_PER_HR.get(w["sport"], 400))
        fuel.append({"label": "Estimated burn", "value": f"~{kcal:,} kcal"})
        if dur >= 75:
            fuel.append({"label": "Carbs during", "value": f"{round(dur / 60 * 60)}-{round(dur / 60 * 90)} g (60-90 g/h)"})
            fuel.append({"label": "Fluid during", "value": f"{round(dur / 60 * 16)}-{round(dur / 60 * 24)} oz"})
        elif dur >= 45:
            fuel.append({"label": "Carbs during", "value": "optional: 30-40 g if it's hard or you're fasted"})
        if (w["target_tss"] or 0) >= 100:
            fuel.append({"label": "Before", "value": "carb-rich meal 2-4 h before (0.5-1.8 g/lb)"})
            fuel.append({"label": "After", "value": "20-40 g protein + ~0.5 g/lb carbs within an hour"})
    done = activity_detail(w["activity_id"]) if w.get("activity_id") else None
    from . import plan_view

    w.update(plan_view.display(w, p))
    return {"workout": w, "targets": targets, "fuel": fuel, "completed": done}


def coach_insight(aid: str) -> dict:
    """Claude's take on one session (stored so it's only generated once)."""
    from . import coach

    d = activity_detail(aid)
    if not d:
        raise ValueError("activity not found")
    if not has_claude():
        raise RuntimeError("Add ANTHROPIC_API_KEY to .env to get the coach's analysis.")
    from .coach import ReportOut

    prompt = (f"<context>{coach.context(d['activity']['date'], 7)}</context>\n\n<session>{json.dumps({k: d[k] for k in ('activity', 'type', 'stats', 'hr_zones', 'power_zones', 'power_curve', 'plan')}, default=str)}</session>\n\n"
              "Analyse this one session for the athlete: how it went versus the plan and their thresholds, what the numbers say "
              "(pacing, intensity distribution, efficiency), what it means for the next few days, and one or two concrete things to do differently. "
              "Short headed sections, under 200 words. push_text: a one-line takeaway.")
    out = coach._ask(prompt, ReportOut, effort="medium")
    db.execute("INSERT OR REPLACE INTO activity_insights(activity_id, content) VALUES (?, ?)", (aid, out.report_markdown))
    return {"content": out.report_markdown}
