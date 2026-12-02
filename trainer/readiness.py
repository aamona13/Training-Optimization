"""Recovery-aware fatigue: how much a day's training actually costs, given sleep, HRV and fueling.

Standard PMC (TrainingPeaks / Intervals.icu): ATL = 7-day EWMA of TSS, so the same TSS always means the
same fatigue. Here each day's TSS is scaled by a *strain multiplier* before it enters fatigue:

  readiness z  = weighted z-scores vs. the athlete's own previous 60 days
                 (ln HRV 35%, resting HR 25% (inverted), sleep 25%, Body Battery peak 15%)
  energy avail = (food eaten - exercise calories) / fat-free mass   [kcal/kg FFM/day]
  multiplier   = 1 + 0.12 * max(0, -z) - 0.05 * max(0, z - 0.5)      (poorly recovered -> costs more)
                   + 0.10 if EA < 30, + 0.20 if EA < 20               (under-fueled -> costs more)
                 clipped to [0.90, 1.40]

Fitness (CTL) still builds from the work actually done; only fatigue (ATL) is adjusted.
"""
import json
import math
from datetime import timedelta

from . import db

WEIGHTS = {"hrv": 0.35, "rhr": 0.25, "sleep": 0.25, "bb": 0.15}
SD_FLOOR = {"hrv": 0.05, "rhr": 2.0, "sleep": 0.5, "bb": 8.0}
BASELINE_DAYS, MIN_POINTS = 60, 10


def _stats(vals):
    n = len(vals)
    mean = sum(vals) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / max(1, n - 1))
    return mean, sd


def readiness_series(start: str, end: str) -> dict[str, dict]:
    from .metrics import d2s, s2d

    lo = d2s(s2d(start) - timedelta(days=BASELINE_DAYS))
    rows = {r["date"]: r for r in db.rows(
        "SELECT date, hrv, resting_hr, sleep_hours, body_battery_high FROM wellness WHERE date BETWEEN ? AND ?", (lo, end))}
    raw = {
        "hrv": {d: math.log(r["hrv"]) for d, r in rows.items() if r["hrv"]},
        "rhr": {d: r["resting_hr"] for d, r in rows.items() if r["resting_hr"]},
        "sleep": {d: r["sleep_hours"] for d, r in rows.items() if r["sleep_hours"]},
        "bb": {d: r["body_battery_high"] for d, r in rows.items() if r["body_battery_high"]},
    }
    out = {}
    d, last = s2d(start), s2d(end)
    while d <= last:
        ds = d2s(d)
        b0 = d2s(d - timedelta(days=BASELINE_DAYS))
        parts = {}
        for k, series in raw.items():
            if ds not in series:
                continue
            hist = [v for dd, v in series.items() if b0 <= dd < ds]
            if len(hist) < MIN_POINTS:
                continue
            mean, sd = _stats(hist)
            z = (series[ds] - mean) / max(sd, SD_FLOOR[k])
            if k == "rhr":
                z = -z  # higher resting HR = less recovered
            if k == "sleep":  # relative to your norm, and to an absolute 7.5 h need
                z = 0.5 * z + 0.5 * (series[ds] - 7.5) / 1.0
            parts[k] = max(-3.0, min(3.0, z))
        if parts:
            wsum = sum(WEIGHTS[k] for k in parts)
            z = sum(WEIGHTS[k] * v for k, v in parts.items()) / wsum
            out[ds] = {"z": round(z, 2), "score": int(max(0, min(100, round(50 + 15 * z)))),
                       "parts": {k: round(v, 2) for k, v in parts.items()}}
        d += timedelta(days=1)
    return out


def fat_free_mass_kg(p: dict, weight_kg: float) -> float:
    bf = p.get("body_fat_pct")
    if not bf:
        bf = 15 if (p.get("sex") or "male").lower().startswith("m") else 22
    return weight_kg * (1 - float(bf) / 100)


def energy_availability_series(start: str, end: str) -> dict[str, float]:
    """kcal per kg fat-free mass per day, for days with food logged."""
    from .metrics import current_weight

    p = db.get_profile()
    ffm = fat_free_mass_kg(p, current_weight(p))
    intake = {r["date"]: r["kcal"] for r in db.rows("SELECT date, kcal FROM daily_nutrition WHERE date BETWEEN ? AND ? AND kcal > 500", (start, end))}
    exercise = {}
    for a in db.rows("SELECT date, calories, raw FROM activities WHERE date BETWEEN ? AND ?", (start, end)):
        bmr = (json.loads(a["raw"] or "{}").get("bmrCalories") or 0)
        exercise[a["date"]] = exercise.get(a["date"], 0) + max(0.0, (a["calories"] or 0) - bmr)
    return {d: round((k - exercise.get(d, 0)) / ffm, 1) for d, k in intake.items()}


def multiplier(z: float | None, ea: float | None) -> float:
    m = 1.0
    if z is not None:
        m += 0.12 * max(0.0, -z) - 0.05 * max(0.0, z - 0.5)
    if ea is not None:
        m += 0.20 if ea < 20 else 0.10 if ea < 30 else 0.0
    return round(max(0.90, min(1.40, m)), 3)


def explain(z: float | None, ea: float | None, m: float) -> str:
    bits = []
    if z is not None:
        bits.append(f"readiness {int(max(0, min(100, round(50 + 15 * z))))}/100")
    if ea is not None:
        bits.append(f"energy availability {ea:.0f} kcal/kg FFM" + (" (low)" if ea < 30 else ""))
    return f"training counted ×{m:.2f} toward fatigue" + (f" ({', '.join(bits)})" if bits else "")
