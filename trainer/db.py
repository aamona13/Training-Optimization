import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS activities (
  id TEXT PRIMARY KEY, date TEXT NOT NULL, start_time TEXT, sport TEXT, name TEXT,
  duration_s REAL, distance_m REAL, avg_hr REAL, max_hr REAL, avg_power REAL, np REAL,
  calories REAL, garmin_load REAL, aerobic_te REAL, anaerobic_te REAL, tss REAL,
  source TEXT DEFAULT 'garmin', raw TEXT
);
CREATE INDEX IF NOT EXISTS ix_act_date ON activities(date);

CREATE TABLE IF NOT EXISTS wellness (
  date TEXT PRIMARY KEY, resting_hr REAL, hrv REAL, hrv_status TEXT, sleep_hours REAL,
  sleep_score REAL, body_battery_high REAL, body_battery_low REAL, stress_avg REAL,
  steps REAL, readiness REAL, weight_kg REAL, active_kcal REAL, total_kcal REAL,
  source TEXT DEFAULT 'garmin', raw TEXT
);

CREATE TABLE IF NOT EXISTS food_servings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, time TEXT, meal TEXT,
  food TEXT, amount TEXT, kcal REAL, carbs_g REAL, protein_g REAL, fat_g REAL,
  nutrients TEXT, source TEXT DEFAULT 'cronometer'
);
CREATE INDEX IF NOT EXISTS ix_food_date ON food_servings(date);

CREATE TABLE IF NOT EXISTS daily_nutrition (
  date TEXT PRIMARY KEY, kcal REAL, carbs_g REAL, protein_g REAL, fat_g REAL,
  fiber_g REAL, sodium_mg REAL, potassium_mg REAL, nutrients TEXT,
  source TEXT DEFAULT 'cronometer'
);

CREATE TABLE IF NOT EXISTS planned_workouts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, sport TEXT, title TEXT,
  description TEXT, duration_min REAL, intensity TEXT, target_tss REAL,
  status TEXT DEFAULT 'planned', activity_id TEXT, created_by TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_plan_date ON planned_workouts(date);

CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  author TEXT, date TEXT, workout_id INTEGER, text TEXT
);

CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, kind TEXT, push_text TEXT,
  content TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, sent INTEGER DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_report ON reports(date, kind);

CREATE TABLE IF NOT EXISTS sync_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT DEFAULT CURRENT_TIMESTAMP,
  source TEXT, status TEXT, message TEXT
);

CREATE TABLE IF NOT EXISTS nutrition_corrections (
  id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, food TEXT NOT NULL, new_label TEXT, note TEXT,
  kcal REAL, carbs_g REAL, protein_g REAL, fat_g REAL, fiber_g REAL,          -- corrected values for the food
  d_kcal REAL, d_carbs_g REAL, d_protein_g REAL, d_fat_g REAL, d_fiber_g REAL, -- change applied to the day total
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS day_targets (
  date TEXT PRIMARY KEY, kcal REAL, carbs_g REAL, protein_g REAL, fat_g REAL, reason TEXT,
  source TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS activity_insights (activity_id TEXT PRIMARY KEY, content TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS imported_files (hash TEXT PRIMARY KEY, path TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
"""

DEFAULT_PROFILE = {
    "name": "", "race_name": "Ironman", "race_date": "", "weight_kg": 75, "height_cm": 178,
    "age": 30, "sex": "male", "ftp_w": 250, "threshold_hr": 165, "max_hr": 190,
    "css_sec_per_100m": 110, "run_threshold_pace_sec_per_km": 285,
    "weekly_hours": 12, "rest_day": "Monday", "long_ride_day": "Saturday", "long_run_day": "Sunday",
    "goals": "", "limiters": "", "notes": "", "cronometer_autosync": False,
    "nutrition_goals": {}, "morning_time": "", "evening_time": "", "weight_set_at": "",
}


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init():
    with db() as c:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute("PRAGMA table_info(wellness)")}
        for col in ("vo2max_run", "vo2max_bike"):
            if col not in cols:
                c.execute(f"ALTER TABLE wellness ADD COLUMN {col} REAL")
        if "kcal_offset" not in {r[1] for r in c.execute("PRAGMA table_info(day_targets)")}:
            c.execute("ALTER TABLE day_targets ADD COLUMN kcal_offset REAL")
        pcols = {r[1] for r in c.execute("PRAGMA table_info(planned_workouts)")}
        for col, typ in (("distance_m", "REAL"), ("lift_focus", "TEXT"), ("bullets", "TEXT")):
            if col not in pcols:
                c.execute(f"ALTER TABLE planned_workouts ADD COLUMN {col} {typ}")
        c.execute("UPDATE planned_workouts SET target_tss=CAST(duration_min/60.0*40 AS INT) WHERE sport='strength' AND target_tss=0 AND duration_min>0")


def rows(sql: str, params=()) -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def one(sql: str, params=()) -> dict | None:
    r = rows(sql, params)
    return r[0] if r else None


def execute(sql: str, params=()) -> int:
    with db() as c:
        cur = c.execute(sql, params)
        return cur.lastrowid


def get_profile() -> dict:
    p = dict(DEFAULT_PROFILE)
    for r in rows("SELECT key, value FROM profile"):
        p[r["key"]] = json.loads(r["value"])
    return p


def set_profile(updates: dict):
    with db() as c:
        for k, v in updates.items():
            if k in DEFAULT_PROFILE:
                c.execute("INSERT OR REPLACE INTO profile(key, value) VALUES (?, ?)", (k, json.dumps(v)))


def log_sync(source: str, status: str, message: str = ""):
    execute("INSERT INTO sync_log(source, status, message) VALUES (?,?,?)", (source, status, message[:2000]))


def save_report(day: str, kind: str, push_text: str, content: str) -> int:
    with db() as c:
        c.execute(
            "INSERT INTO reports(date, kind, push_text, content) VALUES (?,?,?,?) "
            "ON CONFLICT(date, kind) DO UPDATE SET push_text=excluded.push_text, content=excluded.content, "
            "created_at=CURRENT_TIMESTAMP, sent=0",
            (day, kind, push_text, content),
        )
        return c.execute("SELECT id FROM reports WHERE date=? AND kind=?", (day, kind)).fetchone()[0]


def today() -> str:
    return date.today().isoformat()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")
