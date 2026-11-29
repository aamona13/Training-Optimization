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


class CommentOut(BaseModel):
    reply: str = Field(description="Direct reply to the athlete's comment, conversational, under 150 words")
    replace_dates: list[str] = Field(description="Dates (YYYY-MM-DD) whose planned workouts should be replaced; empty if no plan change")
    workouts: list[Workout] = Field(description="New workouts for exactly the replace_dates (use sport 'rest' for a rest day)")
    nutrition_goals: NutritionGoals | None = Field(description="The complete new set of nutrition goals if the athlete asked to change them (start from current_nutrition_goals); otherwise null")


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
    for a in db.rows("SELECT date, sport, name, ROUND(duration_s/60) min, distance_m, avg_hr, avg_power, np, ROUND(tss) tss, aerobic_te "
                     "FROM activities WHERE date BETWEEN ? AND ? ORDER BY date", (ago(14), day)):
        dist = a.pop("distance_m") or 0
        if a["sport"] == "swim":
            a["yards"] = round(dist / metrics.M_PER_YD)
        elif dist:
            a["miles"] = round(dist / metrics.M_PER_MI, 1)
        acts.append(a)
    well = db.rows("SELECT date, resting_hr, hrv, hrv_status, sleep_hours, sleep_score, body_battery_high, stress_avg, ROUND(weight_kg*2.20462,1) weight_lb "
                   "FROM wellness WHERE date BETWEEN ? AND ? ORDER BY date", (ago(14), day))
    nutr = []
    for r in db.rows("SELECT date, kcal, carbs_g, protein_g, fat_g, sodium_mg FROM daily_nutrition WHERE date BETWEEN ? AND ? ORDER BY date", (ago(7), day)):
        t = metrics.nutrition_targets(r["date"])
        nutr.append({**{k: round(v) if isinstance(v, float) else v for k, v in r.items()},
                     "target_kcal": t["kcal"], "target_carbs_g": t["carbs_g"], "target_protein_g": t["protein_g"]})
    plan = db.rows("SELECT id, date, sport, title, duration_min, intensity, target_tss, status FROM planned_workouts "
                   "WHERE date BETWEEN ? AND ? ORDER BY date, id", (ago(7), metrics.d2s(d + timedelta(days=plan_days))))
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
        return {"reply": reply, "changed_dates": [], "nutrition_goals_changed": False}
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
              "otherwise nutrition_goals must be null.")
    out = _ask(prompt, CommentOut, effort="high")
    today = db.today()
    dates = {x for x in out.replace_dates if x >= today}
    if dates:
        _store_workouts(out.workouts, today, "9999-12-31", "claude", only_dates=dates)
    goals_changed = False
    if out.nutrition_goals is not None:
        metrics.save_goals_per_lb(out.nutrition_goals.model_dump())
        goals_changed = True
    db.execute("INSERT INTO comments(author, date, text) VALUES ('coach', ?, ?)", (day, out.reply))
    return {"reply": out.reply, "changed_dates": sorted(dates), "nutrition_goals_changed": goals_changed}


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


def morning_brief(day: str | None = None) -> dict:
    day = day or db.today()
    if has_claude():
        prompt = (f"<context>{context(day, 7)}</context>\n\nWrite the morning brief for {day}. Today's goals: each planned session with its key targets, "
                  f"fuelling targets for the day (targets: {json.dumps({k: v for k, v in metrics.nutrition_targets(day).items() if k not in ('weight_kg', 'carbs_g_per_kg', 'fluid_l', 'training')})}), how last night's recovery data looks, and "
                  "if recovery is poor, a concrete recommended adjustment. Motivating but factual. Under 200 words.")
        out = _ask(prompt, ReportOut, effort="low")
        push, content = out.push_text, out.report_markdown
    else:
        push, content = rules.morning(day)
    db.save_report(day, "morning", push, content)
    return {"push_text": push, "content": content}
