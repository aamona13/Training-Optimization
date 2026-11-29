"""How planned workouts are shown: 'Bike - 25 mi' / 'Endurance · 1h 30m' / bullet-point description."""
import json
import re

from . import metrics

SPORT_NAME = {"bike": "Bike", "run": "Run", "swim": "Swim", "strength": "Lift", "brick": "Brick", "rest": "Rest", "other": "Other"}
TYPE_NAME = {"endurance": "Endurance", "tempo": "Tempo", "technique": "Technique", "threshold": "Threshold", "vo2": "VO2 max",
             "race_pace": "Race pace", "recovery": "Recovery", "mixed": "Mixed", "rest": "Rest"}
# rough planning speeds when the coach didn't give a distance
BIKE_MPH = {"recovery": 14, "technique": 15, "endurance": 17, "mixed": 17, "race_pace": 19, "tempo": 19, "threshold": 20, "vo2": 19}
RUN_PACE_FACTOR = {"recovery": 1.32, "technique": 1.25, "endurance": 1.20, "mixed": 1.15, "race_pace": 1.12, "tempo": 1.09, "threshold": 1.0, "vo2": 0.95}
SWIM_OFFSET = {"recovery": 20, "technique": 18, "endurance": 10, "mixed": 8, "race_pace": 6, "tempo": 5, "threshold": 0, "vo2": -3}

_DIST_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(mi|mile|miles|yd|yds|yard|yards|km|m)\b", re.I)
_LABEL_ONLY = re.compile(r"^(\d+\s*min\s*\|?\s*)?(zone\s*\d|z\d|easy|recovery|endurance|tempo|technique|threshold|steady|race pace|vo2 ?max|calisthenics)?\.?$", re.I)


def _fmt_dur(minutes: float) -> str:
    m = int(round(minutes or 0))
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m} min"


def _distance_m(w: dict, p: dict) -> float | None:
    if w.get("distance_m"):
        return float(w["distance_m"])
    m = _DIST_RE.search(w.get("title") or "")
    if m:
        v, unit = float(m.group(1).replace(",", "")), m.group(2).lower()
        return v * (metrics.M_PER_MI if unit.startswith("mi") else metrics.M_PER_YD if unit.startswith("y") else 1000 if unit == "km" else 1)
    mins, it, sport = w.get("duration_min") or 0, w.get("intensity") or "endurance", w.get("sport")
    if not mins:
        return None
    if sport == "bike":
        return round(mins / 60 * BIKE_MPH.get(it, 17)) * metrics.M_PER_MI
    if sport == "run":
        thr_mi = float(p.get("run_threshold_pace_sec_per_km") or 285) * metrics.M_PER_MI / 1000
        miles = mins * 60 / (thr_mi * RUN_PACE_FACTOR.get(it, 1.2))
        return round(miles * 2) / 2 * metrics.M_PER_MI
    if sport == "swim":
        css_yd = float(p.get("css_sec_per_100m") or 110) * metrics.M_PER_YD
        yards = mins * 60 / (css_yd + SWIM_OFFSET.get(it, 10)) * 100 / 1.15  # ~15% of the time is rest between sets
        return round(yards / 50) * 50 * metrics.M_PER_YD
    return None


def _lift_focus(w: dict) -> str:
    if w.get("lift_focus"):
        return w["lift_focus"]
    title = w.get("title") or ""
    if " - " in title and title.lower().startswith(("lift", "strength")):
        return title.split(" - ", 1)[1].strip()
    text = f"{title} {w.get('description') or ''}".lower()
    for key, name in (("upper", "Upper body"), ("lower", "Lower body"), ("leg", "Lower body"), ("core", "Core"), ("mobility", "Mobility"), ("calisthenic", "Calisthenics")):
        if key in text:
            return name
    return "Full body"


def bullets(w: dict) -> list[str]:
    if w.get("bullets"):
        try:
            b = json.loads(w["bullets"]) if isinstance(w["bullets"], str) else w["bullets"]
            if b:
                return [str(x).strip() for x in b if str(x).strip()]
        except (ValueError, TypeError):
            pass
    desc = (w.get("description") or "").replace("\r", "")
    parts = []
    for line in desc.split("\n"):
        line = line.strip(" -•\t")
        if not line:
            continue
        # split long run-on lines into sentences
        chunks = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])|;\s+|\s\|\s", line) if len(line) > 90 or "|" in line else [line]
        parts += [c.strip(" -•.\t") for c in chunks if c.strip(" -•.\t")]
    return [p for p in parts if not _LABEL_ONLY.match(p)] or ([desc.strip()] if desc.strip() else [])


def display(w: dict, p: dict) -> dict:
    sport = w.get("sport") or "other"
    name = SPORT_NAME.get(sport, sport.title())
    if sport == "rest":
        title = "Rest"
    elif sport == "strength":
        title = f"Lift - {_lift_focus(w)}"
    else:
        d = _distance_m(w, p)
        if d and sport == "swim":
            title = f"{name} - {int(round(d / metrics.M_PER_YD)):,} yd"
        elif d:
            mi = d / metrics.M_PER_MI
            title = f"{name} - {mi:.1f} mi".replace(".0 mi", " mi")
        else:
            title = name
    kind = TYPE_NAME.get(w.get("intensity") or "", (w.get("intensity") or "").replace("_", " ").title())
    sub = "Recovery day" if sport == "rest" else f"{kind} · {_fmt_dur(w.get('duration_min'))}"
    return {"display_title": title, "display_sub": sub, "bullets": bullets(w)}


def enrich(rows: list[dict], p: dict) -> list[dict]:
    for w in rows:
        w.update(display(w, p))
    return rows
