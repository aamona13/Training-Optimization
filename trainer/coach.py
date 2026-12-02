"""The coach: training plans, daily reports, and replies to your comments.

Uses Claude when ANTHROPIC_API_KEY is set; otherwise falls back to the
rule-based engine in rules.py.
"""
import json
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from . import db, metrics, rules
from .config import MODEL, has_claude

Sport = Literal["swim", "bike", "run", "brick", "strength", "rest"]
Intensity = Literal["rest", "recovery", "endurance", "tempo", "threshold", "vo2", "race_pace", "mixed", "technique"]


class Workout(BaseModel):
    date: str = Field(description="YYYY-MM-DD")
    sport: Sport = Field(description="Use 'strength' for lifting. Don't use 'brick': schedule a bike and then a run on the same day and say 'brick' in the run's bullets")
    title: str = Field(description="Format exactly: 'Bike - 25 mi', 'Run - 6.5 mi', 'Swim - 1,500 yd', 'Lift - Lower body', or 'Rest'")
    distance: float | None = Field(description="Planned distance: miles for bike and run, yards for swim; null for lift and rest")
    lift_focus: str | None = Field(description="For strength only: e.g. 'Lower body', 'Upper body', 'Full body', 'Core', 'Calisthenics', 'Mobility'; else null")
    bullets: list[str] = Field(description="3-6 brief bullet points covering the whole session (warm-up, main set with zones/power/pace targets, cool-down, fueling or notes). Each under ~15 words, no markdown")
    description: str = Field(description="One-sentence summary of the session")
    duration_min: int
    intensity: Intensity
    target_tss: int


class PlanOut(BaseModel):
    rationale: str = Field(description="2-5 sentences: phase, focus and why the load is set where it is")
    workouts: list[Workout]


class DayTargets(BaseModel):
    date: str = Field(description="YYYY-MM-DD")
    kcal: int
    carbs_g: int
    protein_g: int
    fat_g: int
    reason: str = Field(description="One short sentence the athlete sees next to the numbers, e.g. 'Carb-loading for tomorrow's 65 mi ride'")


class CommentOut(BaseModel):
    reply: str = Field(description="Direct reply to the athlete's comment, conversational, under 150 words")
    replace_dates: list[str] = Field(description="Dates (YYYY-MM-DD) whose planned workouts should be replaced; empty if no plan change")
    workouts: list[Workout] = Field(description="New workouts for exactly the replace_dates (use sport 'rest' for a rest day)")
    nutrition_goals: NutritionGoals | None = Field(description="The complete new set of nutrition goals if the athlete asked to change them (start from current_nutrition_goals); otherwise null")
    day_targets: list[DayTargets] = Field(description="Only when your reply changes what the athlete should eat on specific days (today or later): the exact calories and macros for those days. The app displays these numbers. Otherwise an empty list")


class CarbsPerLb(BaseModel):
    rest: float
    easy: float
    moderate: float
    hard: float
    very_hard: float


class NutritionGoals(BaseModel):
    carbs_g_per_lb: CarbsPerLb = Field(description="Carbohydrate target in grams per pound of body weight for each training-day type")
    protein_g_per_lb: float
    fat_min_g_per_lb: float = Field(description="Minimum fat in grams per pound; fat fills the remaining calories above this")
    calorie_adjust_kcal: int = Field(description="Daily calorie adjustment vs. maintenance+training, e.g. -300 for gradual fat loss; 0 for none")
    goal_weight_lb: float | None
    notes: str = Field(description="Other nutrition preferences/constraints to remember (diet type, foods to avoid, timing, supplements)")


class ReportOut(BaseModel):
    push_text: str = Field(description="Phone notification body, plain text, max 3 short lines / 300 characters")
    report_markdown: str = Field(description="The full report in Markdown")


class MorningOut(ReportOut):
    targets: DayTargets = Field(description="Today's nutrition targets, decided by you. Start from app_nutrition_targets.today (the app's estimate from Garmin burn, training and carb-loading) and adjust for tomorrow's training, recovery, recent intake and the athlete's goals. The app shows exactly these numbers, and the brief must quote them.")


SYSTEM = """You are an expert Ironman triathlon coach and sports dietitian working with one athlete through a personal training app.
You see their Garmin data (activities, HRV, resting HR, sleep, body battery, training readiness), their Cronometer nutrition logs,
their computed training load (TSS, CTL fitness, ATL fatigue, TSB form), the current plan, and their own comments.

Coaching principles:
- Periodise toward race day: base -> build -> peak -> taper (2-3 weeks). Roughly 80% of volume low intensity. A lighter week about every 3-4 weeks.
- Keep CTL ramp to about 5-8 TSS/day per week at most. Respect the athlete's available hours, rest day, and long-session days.
- Adapt to recovery data: suppressed HRV, elevated resting HR, poor sleep or very negative TSB mean reduce intensity or volume. Say so plainly.
- Respect what the athlete tells you in comments (schedule constraints, niggles, preferences, how sessions felt). Injury or pain: be conservative and suggest seeing a professional.
- Nutrition: periodise carbohydrate to training load, ~1.6-2.2 g/kg protein, practise race fuelling (60-90 g carbs/h) on long sessions, watch sodium, iron, vitamin D, calcium, magnesium.
- Be specific: zones, power as % FTP, pace, HR, durations. Use the athlete's thresholds from the profile.
- Be honest and concise. Don't invent data that isn't in the context; if something is missing (e.g. no nutrition logged), say so.
Dates are ISO (YYYY-MM-DD).
Units: the athlete is in the US. Always write distances in miles (bike/run) and yards (swim), paces per mile and per 100 yd,
body weight in pounds, fluids in fluid ounces, elevation in feet, temperature in °F. Macros stay in grams, sodium in mg,
carbohydrate/protein targets as g/lb. The context data is already in these units.
Planned sessions: plan_window[].session holds the exact workout the athlete will see in the app. When you describe a planned
session, reproduce it faithfully: same distances, sets, paces, power, HR and rest. Never invent or replace intervals or targets.
If you think a session should change (recovery, fatigue, schedule), say so as a clearly labelled suggestion; only replace_dates
in chat actually changes the plan.
Daily nutrition targets: YOU decide each day's calories and macros. app_nutrition_targets gives the app's estimate (from Garmin burn,
the day's training and carb-loading before long or hard sessions) as your starting point, plus any targets you already set (coach_set).
In the morning brief you set today's targets; in chat, set day_targets whenever your advice changes what to eat on a day. The athlete's
app shows exactly the numbers you set, so your written advice and your numbers must always match. Keep calories ≈ 4×(carbs+protein) + 9×fat.
Calorie rules: base every day on projected_full_day_burn (resting + active so far + planned sessions still to do + usual rest-of-day
movement). Never set calories below projected burn unless the athlete has a deliberate deficit (deliberate_deficit_kcal < 0). Go above
burn when it helps: refuelling the day after a long/hard session, carb-loading the day before one, or poor recovery (low HRV,
short sleep, high resting HR). The app keeps your intent as "burn + X", so the target keeps tracking the athlete's real burn as Garmin syncs.
Nutrition goals: the athlete can customise their daily targets (carbs per day type, protein, fat minimum, calorie adjustment,
goal weight). When they ask to change them, return the full updated set; keep changes evidence-based and flag anything risky
(e.g. aggressive deficits during heavy training, very low carbs before key sessions)."""


def _client():
    import anthropic

    return anthropic.Anthropic()


def _ask(prompt: str, out_model, effort: str = "medium"):
    import anthropic

    # Streamed with a large output cap: long plans (plus the model's thinking) can exceed 16k tokens,
    # and streaming avoids HTTP timeouts on long responses.
    with _client().messages.stream(
        model=MODEL,
        max_tokens=64000,
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": prompt}],
        output_format=out_model,
        output_config={"effort": effort},
        # If a safety classifier declines, retry server-side on a fallback model.
        extra_headers={"anthropic-beta": "server-side-fallback-2026-07-01"},
        extra_body={"fallbacks": "default"},
    ) as stream:
        resp = stream.get_final_message()
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request")
    if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
        raise RuntimeError("The coach's answer was cut off before it finished (it ran past the length limit). Try fewer days at once.")
    return resp.parsed_output


# ------------------------------------------------------------------ context

def _targets_brief(day: str) -> dict:
    f = metrics.nutrition_targets(day, formula_only=True)
    ks = f["kcal_source"]
    out = {"date": day, "projected_full_day_burn": ks.get("projected_burn"),
           "burn_parts": {k: ks.get(k) for k in ("bmr", "active", "planned_remaining", "rest_of_day", "daily_activity", "training") if ks.get(k) is not None},
           "deliberate_deficit_kcal": ks.get("adjust") or 0,
           "app_estimate": {"day_type": f["day_type"], "kcal": f["kcal"], "carbs_g": f["carbs_g"], "protein_g": f["protein_g"],
                            "fat_g": f["fat_g"], "carb_loading_for": (f.get("preload") or {}).get("for"),
                            "refuelling_after": (f.get("postload") or {}).get("for")}}
    o = db.one("SELECT kcal, carbs_g, protein_g, fat_g, reason FROM day_targets WHERE date=?", (day,))
    if o:
        out["coach_set"] = o
    return out


def _pace(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def _profile_us(p: dict) -> dict:
    """Profile as the coach sees it: US units, no internal flags."""
    q = {k: v for k, v in p.items() if k not in ("cronometer_autosync", "nutrition_goals", "weight_kg", "height_cm", "morning_time", "evening_time",
                                                 "css_sec_per_100m", "run_threshold_pace_sec_per_km", "units")}
    if not p.get("rest_day"):
        q["rest_day"] = "none - athlete wants to train every day; build recovery in with easy/technique sessions instead of full rest days"
    if p.get("weight_kg"):
        q["weight_lb"] = round(float(p["weight_kg"]) * metrics.LB_PER_KG, 1)
    if p.get("height_cm"):
        inches = float(p["height_cm"]) / 2.54
        q["height"] = f"{int(inches // 12)} ft {round(inches % 12)} in"
    if p.get("css_sec_per_100m"):
        q["swim_css_per_100yd"] = _pace(float(p["css_sec_per_100m"]) * metrics.M_PER_YD)
    if p.get("run_threshold_pace_sec_per_km"):
        q["run_threshold_pace_per_mile"] = _pace(float(p["run_threshold_pace_sec_per_km"]) * metrics.M_PER_MI / 1000)
    return q


def context(day: str | None = None, plan_days: int = 14) -> str:
    day = day or db.today()
    d = metrics.s2d(day)
    p = _profile_us(db.get_profile())
    race = p.get("race_date")
    weeks_to_race = round((metrics.s2d(race) - d).days / 7, 1) if race else None
    fit = metrics.fitness_series(days_back=42, days_forward=plan_days)
    past = [f for f in fit if not f["projected"]]
    ago = lambda n: metrics.d2s(d - timedelta(days=n))
    acts = []
    for a in db.rows("SELECT date, sport, name, ROUND(duration_s/60) min, distance_m, avg_hr, avg_power, np, ROUND(tss) tss, ROUND(aerobic_te, 1) aerobic_te, raw "
                     "FROM activities WHERE date BETWEEN ? AND ? ORDER BY date", (ago(14), day)):
        raw = json.loads(a.pop("raw") or "{}")
        dist = a.pop("distance_m") or 0
        spd = raw.get("averageSpeed")
        if a["sport"] == "swim":
            a["yards"] = round(dist / metrics.M_PER_YD)
            if spd:
                a["pace_per_100yd"] = _pace(100 * metrics.M_PER_YD / spd)
            if raw.get("averageSwimCadenceInStrokesPerMinute"):
                a["stroke_rate_spm"] = round(raw["averageSwimCadenceInStrokesPerMinute"])
            if raw.get("averageSwolf"):
                a["swolf"] = round(raw["averageSwolf"])
        elif dist:
            a["miles"] = round(dist / metrics.M_PER_MI, 1)
        if a["sport"] == "run":
            if spd:
                a["pace_per_mile"] = _pace(metrics.M_PER_MI / spd)
            if raw.get("averageRunningCadenceInStepsPerMinute"):
                a["cadence_spm"] = round(raw["averageRunningCadenceInStepsPerMinute"])
        if a["sport"] == "bike":
            if spd:
                a["mph"] = round(spd * 2.23694, 1)
            if raw.get("averageBikingCadenceInRevPerMinute"):
                a["cadence_rpm"] = round(raw["averageBikingCadenceInRevPerMinute"])
        acts.append(a)
    well = db.rows("SELECT date, resting_hr, hrv, hrv_status, sleep_hours, sleep_score, body_battery_high, stress_avg, ROUND(weight_kg*2.20462,1) weight_lb "
                   "FROM wellness WHERE date BETWEEN ? AND ? ORDER BY date", (ago(14), day))
    nutr = []
    for r in db.rows("SELECT date, kcal, carbs_g, protein_g, fat_g, sodium_mg FROM daily_nutrition WHERE date BETWEEN ? AND ? ORDER BY date", (ago(7), day)):
        t = metrics.nutrition_targets(r["date"])
        nutr.append({**{k: round(v) if isinstance(v, float) else v for k, v in r.items()},
                     "target_kcal": t["kcal"], "target_carbs_g": t["carbs_g"], "target_protein_g": t["protein_g"]})
    from . import plan_view

    plan = db.rows("SELECT * FROM planned_workouts WHERE date BETWEEN ? AND ? ORDER BY date, id", (ago(7), metrics.d2s(d + timedelta(days=plan_days))))
    detail_until = metrics.d2s(d + timedelta(days=2))
    prof = db.get_profile()
    for w in plan:
        view = plan_view.display(w, prof)
        keep = {"id": w["id"], "date": w["date"], "sport": w["sport"], "title": view["display_title"], "duration_min": w["duration_min"],
                "intensity": w["intensity"], "target_tss": w["target_tss"], "status": w["status"]}
        if day <= w["date"] <= detail_until:  # the exact session as written in the plan
            keep["session"] = view["bullets"]
        w.clear()
        w.update(keep)
    comments = db.rows("SELECT created_at, author, date, workout_id, text FROM comments ORDER BY id DESC LIMIT 20")[::-1]
    ctx = {
        "today": day, "weekday": d.strftime("%A"), "profile": p, "weeks_to_race": weeks_to_race,
        "suggested_phase": rules.phase(weeks_to_race),
        "fitness_now": past[-1] if past else None,
        "fitness_42d_ago": past[0] if past else None,
        "projected_end_of_plan": fit[-1] if fit else None,
        "weekly_volume": [{"week": w["week"], "hours": {k: w[k] for k in ("swim", "bike", "run", "strength", "other")}, "strength_sessions": w["strength_sessions"], "vo2max_run": w.get("vo2max_run"), "vo2max_bike": w.get("vo2max_bike"), "tss": w["tss"],
                           "swim_yd": round(w["swim_km"] * 1000 / metrics.M_PER_YD), "bike_mi": round(w["bike_km"] * 1000 / metrics.M_PER_MI, 1),
                           "run_mi": round(w["run_km"] * 1000 / metrics.M_PER_MI, 1)} for w in metrics.weekly_volume(6)],
        "current_nutrition_goals": metrics.goals_per_lb(),
        "app_nutrition_targets": {lbl: _targets_brief(dd) for lbl, dd in (("today", day), ("tomorrow", metrics.d2s(d + timedelta(days=1))))},
        "plan_compliance_28d": metrics.compliance(28),
        "recovery_flags_today": metrics.recovery_flags(day),
        "hrv_baseline_28d": metrics.baseline("hrv", day), "rhr_baseline_28d": metrics.baseline("resting_hr", day),
        "activities_14d": acts, "wellness_14d": well, "nutrition_7d_vs_target": nutr,
        "micronutrients_7d_avg_vs_target": metrics.micro_status(ago(7), day),
        "plan_window": plan, "recent_comments": comments,
    }
    return json.dumps(ctx, default=str, separators=(",", ":"))


# ------------------------------------------------------------------ plan

def _store_workouts(workouts, start: str, end: str, by: str, only_dates: set[str] | None = None):
    with db.db() as c:
        if only_dates is not None:
            for dd in only_dates:
                c.execute("DELETE FROM planned_workouts WHERE date=? AND status='planned'", (dd,))
        else:
            c.execute("DELETE FROM planned_workouts WHERE date BETWEEN ? AND ? AND status='planned'", (start, end))
        for w in workouts:
            w = w if isinstance(w, dict) else w.model_dump()
            if only_dates is None and not (start <= w["date"] <= end):
                continue
            if only_dates is not None and w["date"] not in only_dates:
                continue
            dist = w.get("distance")
            dist_m = None
            if dist:
                dist_m = float(dist) * (metrics.M_PER_YD if w["sport"] == "swim" else metrics.M_PER_MI)
            c.execute("INSERT INTO planned_workouts(date,sport,title,description,duration_min,intensity,target_tss,created_by,distance_m,lift_focus,bullets) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (w["date"], w["sport"], w["title"], w["description"], w["duration_min"], w["intensity"], w["target_tss"], by,
                       dist_m, w.get("lift_focus"), json.dumps(w["bullets"]) if w.get("bullets") else None))


def generate_plan(days: int = 14, start: str | None = None, instructions: str = "") -> str:
    start = start or db.today()
    end = metrics.d2s(metrics.s2d(start) + timedelta(days=days - 1))
    if has_claude():
        prompt = (f"<context>{context(start, days)}</context>\n\n"
                  f"Write the training plan for {start} to {end} inclusive: one entry per session, at least one entry per day "
                  f"(use sport 'rest' with 0 minutes for rest days). Days that already have completed workouts in plan_window: plan only what's "
                  f"still sensible for the remainder of that day. Take the athlete's recent comments into account."
                  + (f"\n\nExtra instructions from the athlete: {instructions}" if instructions else ""))
        out = _ask(prompt, PlanOut, effort="high")
        _store_workouts(out.workouts, start, end, "claude")
        rationale = out.rationale
    else:
        ws = rules.plan(start, days)
        _store_workouts(ws, start, end, "rules")
        rationale = rules.plan_rationale(start)
    db.execute("INSERT INTO comments(author, date, text) VALUES ('coach', ?, ?)", (start, f"New plan {start} to {end}: {rationale}"))
    return rationale


def reply_to_comment(text: str, day: str | None = None, workout_id: int | None = None) -> dict:
    db.execute("INSERT INTO comments(author, date, workout_id, text) VALUES ('athlete', ?, ?, ?)", (day, workout_id, text))
    if not has_claude():
        reply = "Noted. (Add an Anthropic API key to have the coach respond and adjust the plan automatically.)"
        db.execute("INSERT INTO comments(author, date, text) VALUES ('coach', ?, ?)", (day, reply))
        return {"reply": reply, "changed_dates": [], "nutrition_goals_changed": False, "target_days": []}
    target = ""
    if workout_id:
        w = db.one("SELECT * FROM planned_workouts WHERE id=?", (workout_id,))
        if w:
            target = f"\nThe comment is about this planned workout: {json.dumps(w, default=str)}"
    prompt = (f"<context>{context()}</context>\n\nThe athlete just commented:{target}\n<comment>{text}</comment>\n\n"
              "Reply to them. If the comment means the plan should change (schedule conflict, fatigue, niggle, preference, how a session felt), "
              "list the affected future dates (today or later) in replace_dates and give the complete new set of workouts for those dates. "
              "Otherwise leave both lists empty. If they ask to change their nutrition goals (or clearly state a new goal such as losing "
              "weight, more protein, a diet type), return nutrition_goals with the complete updated set and explain the change in your reply; "
              "otherwise nutrition_goals must be null. If your reply changes what they should eat on a specific day (today or later), "
              "return day_targets with exact numbers for those days; otherwise day_targets must be empty.")
    out = _ask(prompt, CommentOut, effort="high")
    today = db.today()
    dates = {x for x in out.replace_dates if x >= today}
    if dates:
        _store_workouts(out.workouts, today, "9999-12-31", "claude", only_dates=dates)
    goals_changed = False
    if out.nutrition_goals is not None:
        metrics.save_goals_per_lb(out.nutrition_goals.model_dump())
        goals_changed = True
    target_days = []
    for t in out.day_targets or []:
        if t.date >= today:
            metrics.set_day_targets(t.date, t.kcal, t.carbs_g, t.protein_g, t.fat_g, t.reason, "coach-chat")
            target_days.append(t.date)
    db.execute("INSERT INTO comments(author, date, text) VALUES ('coach', ?, ?)", (day, out.reply))
    return {"reply": out.reply, "changed_dates": sorted(dates), "nutrition_goals_changed": goals_changed or bool(target_days),
            "target_days": sorted(target_days)}


# ------------------------------------------------------------------ reports

def evening_report(day: str | None = None) -> dict:
    day = day or db.today()
    tomorrow = metrics.d2s(metrics.s2d(day) + timedelta(days=1))
    if has_claude():
        prompt = (f"<context>{context(day, 7)}</context>\n\nWrite the end-of-day summary for {day}. Cover: what was planned vs what was done "
                  f"(and quality of execution where data allows), training load and form trend, nutrition vs today's targets "
                  f"(say clearly if no food was logged), recovery signals, one or two specific things to do better, and a preview of tomorrow ({tomorrow}). "
                  "Use short headed sections and bullets. Keep it under 300 words.")
        out = _ask(prompt, ReportOut, effort="medium")
        push, content = out.push_text, out.report_markdown
    else:
        push, content = rules.evening(day)
    db.save_report(day, "evening", push, content)
    return {"push_text": push, "content": content}


def retarget_day(day: str | None = None) -> dict:
    """Have the coach (re)decide one day's calories and macros with the latest burn and adjacent sessions."""
    day = day or db.today()
    if not has_claude():
        metrics.clear_day_targets(day)
        return {"reason": "app estimate (no coach key)"}
    prompt = (f"<context>{context(day, 3)}</context>\n\nSet the athlete's nutrition targets for {day} in `targets`, following the calorie "
              "rules: start from app_nutrition_targets (projected_full_day_burn and app_estimate), and account for yesterday's and "
              "tomorrow's sessions and recovery data. push_text: one line summarising the targets; report_markdown: "
              "2-3 short bullets explaining why.")
    out = _ask(prompt, MorningOut, effort="low")
    t = out.targets
    metrics.set_day_targets(day, t.kcal, t.carbs_g, t.protein_g, t.fat_g, t.reason, "coach-retarget")
    return {"reason": t.reason, "why": out.report_markdown}


def morning_brief(day: str | None = None) -> dict:
    day = day or db.today()
    if has_claude():
        prompt = (f"<context>{context(day, 7)}</context>\n\nWrite the morning brief for {day}. Today's goals: each planned session exactly as written in plan_window[].session (same sets, paces and rest; don't add or change anything), "
                  "today's nutrition targets (decide them in `targets`, starting from app_nutrition_targets.today, and quote those exact numbers in the brief), "
                  "how last night's recovery data looks, and if recovery is poor, a concrete recommended adjustment. Motivating but factual. Under 200 words.")
        out = _ask(prompt, MorningOut, effort="medium")
        t = out.targets
        metrics.set_day_targets(day, t.kcal, t.carbs_g, t.protein_g, t.fat_g, t.reason, "coach-morning")
        push, content = out.push_text, out.report_markdown
    else:
        push, content = rules.morning(day)
    db.save_report(day, "morning", push, content)
    return {"push_text": push, "content": content}
