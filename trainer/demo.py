"""Synthetic data so the dashboard can be explored before connecting accounts."""
import json
import random
from datetime import date, timedelta

from . import db, metrics, rules


def load(days: int = 120):
    if db.one("SELECT 1 AS x FROM activities WHERE source!='demo' LIMIT 1"):
        print("Real data present - not loading demo data.")
        return
    clear(quiet=True)
    rnd = random.Random(42)
    p = db.get_profile()
    if not p.get("race_date"):
        db.set_profile({"race_date": (date.today() + timedelta(weeks=30)).isoformat(), "race_name": "Ironman (demo)"})
        p = db.get_profile()
    start = date.today() - timedelta(days=days)
    # Past plan via the rules engine, then simulate mostly-compliant execution
    past_plan = rules.plan(start.isoformat(), days + 1)
    with db.db() as c:
        for i, w in enumerate(past_plan):
            c.execute("INSERT INTO planned_workouts(date,sport,title,description,duration_min,intensity,target_tss,created_by) VALUES (?,?,?,?,?,?,?, 'demo')",
                      (w["date"], w["sport"], w["title"], w["description"], w["duration_min"], w["intensity"], w["target_tss"]))
    n = 0
    ramp = lambda d: 0.75 + 0.35 * ((d - start).days / days)
    for w in past_plan:
        d = metrics.s2d(w["date"])
        if w["sport"] == "rest" or d >= date.today() or rnd.random() < 0.08:
            continue
        sport = "bike" if w["sport"] == "brick" else w["sport"]
        dur = w["duration_min"] * 60 * rnd.uniform(0.85, 1.1) * ramp(d)
        speed = {"swim": 0.85, "bike": 8.3, "run": 3.2, "strength": 0}.get(sport, 0)
        hr = {"recovery": 125, "endurance": 138, "technique": 130, "tempo": 150, "threshold": 160, "race_pace": 147}.get(w["intensity"], 135)
        row = {"id": f"demo-{n}", "date": w["date"], "start_time": f"{w['date']} 06:30:00", "sport": sport, "name": w["title"],
               "duration_s": round(dur), "distance_m": round(dur * speed), "avg_hr": hr + rnd.randint(-4, 4), "max_hr": hr + 20,
               "avg_power": round(p["ftp_w"] * {"endurance": 0.68, "threshold": 0.85, "tempo": 0.78}.get(w["intensity"], 0.65)) if sport == "bike" else None,
               "calories": round(dur / 3600 * metrics.SPORT_KCAL_PER_HR.get(sport, 400)), "source": "demo"}
        row["np"] = round(row["avg_power"] * 1.04) if row["avg_power"] else None
        row["tss"] = metrics.estimate_tss(row, p)
        db.execute(f"INSERT INTO activities({','.join(row)}) VALUES ({','.join('?'*len(row))})", tuple(row.values()))
        n += 1
    kg = float(p["weight_kg"]) + 1.5
    for i in range(days + 1):
        d = start + timedelta(days=i)
        ds = d.isoformat()
        t = metrics.day_training(ds)
        tired = t["tss"] > 150
        db.execute("INSERT OR REPLACE INTO wellness(date,resting_hr,hrv,hrv_status,sleep_hours,sleep_score,body_battery_high,stress_avg,steps,readiness,weight_kg,source) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?, 'demo')",
                   (ds, 48 + rnd.randint(-2, 3) + (3 if tired else 0), 62 + rnd.randint(-8, 8) - (7 if tired else 0), "BALANCED",
                    round(rnd.uniform(6.0, 8.4), 1), rnd.randint(60, 92), rnd.randint(55, 100), rnd.randint(18, 40),
                    rnd.randint(6000, 14000), rnd.randint(40, 90), round(kg - 1.5 * i / days + rnd.gauss(0, 0.25), 1)))
        if d > date.today() or rnd.random() < 0.1:
            continue
        tg = metrics.nutrition_targets(ds)
        f = rnd.uniform(0.8, 1.05)
        nutr = {"Energy (kcal)": tg["kcal"] * f, "Carbs (g)": tg["carbs_g"] * f * rnd.uniform(0.8, 1.0), "Protein (g)": tg["protein_g"] * rnd.uniform(0.8, 1.1),
                "Fat (g)": tg["fat_g"] * rnd.uniform(0.9, 1.2), "Fiber (g)": rnd.uniform(22, 45), "Sodium (mg)": rnd.uniform(2000, 4200),
                "Potassium (mg)": rnd.uniform(2600, 4500), "Magnesium (mg)": rnd.uniform(280, 520), "Calcium (mg)": rnd.uniform(700, 1300),
                "Iron (mg)": rnd.uniform(10, 22), "Zinc (mg)": rnd.uniform(8, 16), "Vitamin D (IU)": rnd.uniform(150, 700),
                "B12 (Cobalamin) (µg)": rnd.uniform(2, 8), "Vitamin C (mg)": rnd.uniform(50, 200), "Folate (µg)": rnd.uniform(300, 650),
                "Omega-3 (g)": rnd.uniform(0.6, 2.4)}
        nutr = {k: round(v, 1) for k, v in nutr.items()}
        db.execute("INSERT OR REPLACE INTO daily_nutrition(date,kcal,carbs_g,protein_g,fat_g,fiber_g,sodium_mg,potassium_mg,nutrients,source) VALUES (?,?,?,?,?,?,?,?,?, 'demo')",
                   (ds, nutr["Energy (kcal)"], nutr["Carbs (g)"], nutr["Protein (g)"], nutr["Fat (g)"], nutr["Fiber (g)"], nutr["Sodium (mg)"], nutr["Potassium (mg)"], json.dumps(nutr)))
        if d == date.today():
            for meal, food, amt, kc, cb, pr, ft in [("Breakfast", "Rolled oats", "80 g", 300, 54, 10, 5), ("Breakfast", "Banana", "120 g", 107, 27, 1, 0),
                                                    ("Lunch", "Chicken breast, cooked", "180 g", 297, 0, 56, 6), ("Lunch", "White rice, cooked", "250 g", 325, 70, 7, 1),
                                                    ("Snack", "Greek yogurt 2%", "200 g", 146, 8, 20, 4), ("Dinner", "Salmon, cooked", "170 g", 350, 0, 38, 21)]:
                db.execute("INSERT INTO food_servings(date,time,meal,food,amount,kcal,carbs_g,protein_g,fat_g,nutrients,source) VALUES (?,?,?,?,?,?,?,?,?,?, 'demo')",
                           (ds, "", meal, food, amt, kc, cb, pr, ft, "{}"))
    metrics.match_plan_to_activities(start.isoformat(), date.today().isoformat())
    # future plan
    fut = rules.plan((date.today() + timedelta(days=1)).isoformat(), 14)
    with db.db() as c:
        for w in fut:
            c.execute("INSERT INTO planned_workouts(date,sport,title,description,duration_min,intensity,target_tss,created_by) VALUES (?,?,?,?,?,?,?, 'demo')",
                      (w["date"], w["sport"], w["title"], w["description"], w["duration_min"], w["intensity"], w["target_tss"]))
    print(f"Demo data loaded: {n} activities over {days} days. Remove with: python -m trainer.cli clear-demo")


def clear(quiet=False):
    with db.db() as c:
        for t in ("activities", "wellness", "daily_nutrition", "food_servings"):
            c.execute(f"DELETE FROM {t} WHERE source='demo'")
        c.execute("DELETE FROM planned_workouts WHERE created_by='demo'")
        c.execute("DELETE FROM reports")
    if not quiet:
        print("Demo data removed.")
