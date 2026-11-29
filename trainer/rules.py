"""Rule-based fallback coach (used when no Anthropic API key is configured)."""
from datetime import timedelta

from . import db, metrics

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
TSS_PER_HR = {"rest": 0, "recovery": 40, "endurance": 55, "technique": 45, "tempo": 70, "threshold": 85,
              "vo2": 90, "race_pace": 75, "mixed": 65}


def phase(weeks_to_race):
    if weeks_to_race is None:
        return "base (no race date set)"
    if weeks_to_race < 0:
        return "off-season / recovery"
    if weeks_to_race < 1:
        return "race week"
    if weeks_to_race < 3:
        return "taper"
    if weeks_to_race < 8:
        return "peak"
    if weeks_to_race < 20:
        return "build"
    return "base"


def _w(day, sport, title, minutes, intensity, desc):
    minutes = int(round(minutes / 5) * 5)
    import re as _re

    parts = [x.strip(" .") for x in _re.split(r";\s+|\.\s+", desc) if x.strip(" .")]
    return {"date": day, "sport": sport, "title": title, "duration_min": minutes, "intensity": intensity,
            "target_tss": int(minutes / 60 * TSS_PER_HR[intensity]), "description": desc, "bullets": parts}


def _sessions_for_day(day: str, p: dict, hours: float, ph: str) -> list[dict]:
    wd = DAYS[metrics.s2d(day).weekday()]
    m = hours * 60
    q = {"base": "tempo", "build": "threshold", "peak": "race_pace"}.get(ph.split()[0], "tempo")
    ftp, thr = p.get("ftp_w") or 250, p.get("threshold_hr") or 165
    if p.get("race_date") and day == p["race_date"]:
        return [_w(day, "brick", "RACE DAY", 660, "race_pace", "Execute race plan. 80-90 g carbs/h on the bike, 60-75 g/h on the run.")]
    if p.get("rest_day") and wd == p["rest_day"]:
        return [_w(day, "rest", "Rest day", 0, "rest", "Full rest. Mobility, sleep, eat well.")]
    if wd == p.get("long_ride_day", "Saturday"):
        out = [_w(day, "bike", "Long ride Z2", m * 0.28, "endurance",
                  f"Steady Z2 at {int(ftp*0.65)}-{int(ftp*0.75)} W. Practise race fuelling: 70-90 g carbs/h, 500-750 ml fluid/h.")]
        if ph.startswith(("build", "peak")):
            out.append(_w(day, "run", "Brick run off the bike", 20, "race_pace", "Run straight off the bike at goal Ironman pace."))
        return out
    if wd == p.get("long_run_day", "Sunday"):
        return [_w(day, "run", "Long run Z2", m * 0.14, "endurance", f"Easy Z2, HR under {int(thr*0.89)} bpm. Fuel 40-60 g carbs/h after 75 min.")]
    others = [d for d in DAYS if d not in (p.get("rest_day"), p.get("long_ride_day"), p.get("long_run_day"))]
    idx = others.index(wd) if wd in others else 0
    css = round((p.get("css_sec_per_100m") or 110) * metrics.M_PER_YD)
    templates = [
        [_w(day, "swim", f"Swim {q} intervals", m * 0.08, q, f"WU 400 yd; main 10x100 yd @ CSS ({css//60}:{css%60:02d}/100 yd) 15s rest; CD 200 yd."),
         _w(day, "run", f"Run {q}", m * 0.08, q, f"WU 15'; 3x10' at threshold HR ~{thr} bpm, 3' easy; CD 10'.")],
        [_w(day, "bike", f"Bike {q} intervals", m * 0.12, q, f"WU 15'; 3x15' at {int(ftp*0.88)}-{int(ftp*0.93)} W, 5' easy; CD 10'.")],
        [_w(day, "swim", "Swim endurance", m * 0.08, "endurance", "Continuous aerobic swim with pull buoy sets; focus on form."),
         _w(day, "run", "Easy run", m * 0.07, "recovery", "Easy conversational pace, Z1-Z2.")],
        [_w(day, "bike", "Bike endurance", m * 0.08, "endurance", "Z2 with 4x1' high-cadence spin-ups."),
         _w(day, "strength", "Strength & mobility", m * 0.05, "recovery", "Squats, deadlifts, single-leg work, core, hip mobility.")],
        [_w(day, "swim", "Recovery swim - technique", m * 0.04, "technique", "Easy drills: catch-up, fingertip drag, 6-kick switch. Keep it relaxed.")],
    ]
    return templates[idx % len(templates)]


def plan(start: str, days: int) -> list[dict]:
    p = db.get_profile()
    base_hours = float(p.get("weekly_hours") or 10)
    out = []
    for i in range(days):
        d = metrics.s2d(start) + timedelta(days=i)
        wtr = (metrics.s2d(p["race_date"]) - d).days / 7 if p.get("race_date") else None
        ph = phase(wtr)
        scale = 1.0
        if d.isocalendar()[1] % 4 == 0 and ph.split()[0] in ("base", "build", "peak"):
            scale = 0.7
        if ph == "taper":
            scale = 0.7 if wtr >= 2 else 0.55
        if ph == "race week":
            scale = 0.35
        out += _sessions_for_day(metrics.d2s(d), p, base_hours * scale, ph)
    return out


def plan_rationale(start: str) -> str:
    p = db.get_profile()
    wtr = (metrics.s2d(p["race_date"]) - metrics.s2d(start)).days / 7 if p.get("race_date") else None
    return (f"Rule-based plan, {phase(wtr)} phase, ~{p.get('weekly_hours')} h/week with every 4th week at 70%. "
            "Long ride and long run on your chosen days; ~80% of time at low intensity.")


def _fmt_targets(t):
    return f"{t['kcal']} kcal, {t['carbs_g']} g carbs, {t['protein_g']} g protein, {t['fat_g']} g fat"


def evening(day: str) -> tuple[str, str]:
    plan_ = db.rows("SELECT * FROM planned_workouts WHERE date=? AND sport!='rest'", (day,))
    acts = db.rows("SELECT * FROM activities WHERE date=?", (day,))
    n = db.one("SELECT * FROM daily_nutrition WHERE date=?", (day,))
    t = metrics.nutrition_targets(day)
    fit = [f for f in metrics.fitness_series(7, 0)][-1]
    tomorrow = metrics.d2s(metrics.s2d(day) + timedelta(days=1))
    tw = db.rows("SELECT title, duration_min FROM planned_workouts WHERE date=? AND sport!='rest'", (tomorrow,))
    lines = [f"## Day summary - {day}", "", "### Training"]
    done = sum(1 for w in plan_ if w["status"] == "completed")
    lines.append(f"- Planned sessions: {len(plan_)}, completed: {done}")
    for a in acts:
        lines.append(f"- {a['sport']}: {a['name']} - {round((a['duration_s'] or 0)/60)} min, TSS {round(a['tss'] or 0)}")
    lines.append(f"- Fitness (CTL) {fit['ctl']}, fatigue (ATL) {fit['atl']}, form (TSB) {fit['tsb']}")
    lines += ["", "### Nutrition"]
    if n and n["kcal"]:
        lines.append(f"- Eaten: {round(n['kcal'])} kcal, {round(n['carbs_g'] or 0)} g C / {round(n['protein_g'] or 0)} g P / {round(n['fat_g'] or 0)} g F")
        lines.append(f"- Target: {_fmt_targets(t)}")
    else:
        lines.append("- No food logged yet - export from Cronometer so tomorrow's plan can account for it.")
    flags = metrics.recovery_flags(day)
    if flags:
        lines += ["", "### Recovery flags"] + [f"- {f}" for f in flags]
    lines += ["", f"### Tomorrow ({tomorrow})"] + ([f"- {w['title']} ({round(w['duration_min'])} min)" for w in tw] or ["- Rest"])
    push = f"Done {done}/{len(plan_)} sessions. Form {fit['tsb']}. " + (f"Ate {round(n['kcal'])}/{t['kcal']} kcal." if n and n['kcal'] else "No food logged.")
    return push, "\n".join(lines)


def morning(day: str) -> tuple[str, str]:
    ws = db.rows("SELECT * FROM planned_workouts WHERE date=? ORDER BY id", (day,))
    t = metrics.nutrition_targets(day)
    w = db.one("SELECT * FROM wellness WHERE date=?", (day,)) or {}
    flags = metrics.recovery_flags(day)
    lines = [f"## Today's goals - {day}", "", "### Training"]
    lines += [f"- **{x['title']}** ({round(x['duration_min'] or 0)} min, {x['intensity']}): {x['description']}" for x in ws] or ["- Rest day"]
    lines += ["", f"### Fuel ({t['day_type']})", f"- {_fmt_targets(t)}", f"- Sodium ~{t['sodium_mg']} mg, fluid ~{t['fluid_oz']} oz"]
    lines += [f"- {f}" for f in t["fueling"]]
    lines += ["", "### Recovery", f"- Sleep {w.get('sleep_hours') or '?'} h, HRV {w.get('hrv') or '?'} ms, resting HR {w.get('resting_hr') or '?'}"
              + (f", weight {round(w['weight_kg'] * metrics.LB_PER_KG, 1)} lb" if w.get('weight_kg') else "")]
    if flags:
        lines += [f"- ⚠ {f}" for f in flags] + ["- Consider swapping intensity for an easy aerobic session today."]
    titles = ", ".join(x["title"] for x in ws if x["sport"] != "rest") or "Rest day"
    push = f"{titles}. Fuel: {t['carbs_g']} g carbs, {t['protein_g']} g protein." + (" Recovery flags - check app." if flags else "")
    return push, "\n".join(lines)
