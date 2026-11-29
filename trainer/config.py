import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

LEGACY_DATA_DIR = ROOT / "data"


def _default_data_dir() -> Path:
    """Keep the live database outside ~/Documents: iCloud 'Desktop & Documents' sync can break a
    SQLite database that's being written to (shows up as 'disk I/O error')."""
    mac = Path.home() / "Library" / "Application Support"
    return mac / "TrainingOptimization" if mac.exists() else LEGACY_DATA_DIR


DATA_DIR = Path(os.getenv("TRAINER_DATA_DIR") or _default_data_dir())
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "trainer.db"
GARMIN_TOKENS = DATA_DIR / "garmin_tokens"


def _migrate_legacy_data():
    """One-time copy of data/ (inside the repo) to the new data folder. The old copy is left untouched."""
    if os.getenv("TRAINER_DATA_DIR"):  # explicit folders (demo/test copies) never receive real data
        return
    if DATA_DIR == LEGACY_DATA_DIR or DB_PATH.exists() or not (LEGACY_DATA_DIR / "trainer.db").exists():
        return
    import shutil
    import sqlite3

    src = sqlite3.connect(LEGACY_DATA_DIR / "trainer.db")
    dst = sqlite3.connect(DB_PATH)
    src.backup(dst)  # consistent copy, including anything still in the WAL
    dst.close()
    src.close()
    for name in ("garmin_personal_token.json", "garmin_tokens"):
        p = LEGACY_DATA_DIR / name
        if p.is_dir():
            shutil.copytree(p, DATA_DIR / name, dirs_exist_ok=True)
        elif p.exists():
            shutil.copy2(p, DATA_DIR / name)


_migrate_legacy_data()

MODEL = "claude-opus-5-5"
KEYRING_SERVICE = "training-optimizer"


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def ntfy_topic() -> str:
    return env("NTFY_TOPIC")


def ntfy_server() -> str:
    return env("NTFY_SERVER", "https://ntfy.sh").rstrip("/")


def dashboard_url() -> str:
    return env("DASHBOARD_URL", "http://localhost:8000")


def watch_dir() -> Path:
    return Path(env("CRONOMETER_WATCH_DIR", "~/Downloads")).expanduser()


def hhmm(name: str, default: str) -> tuple[int, int]:
    h, m = env(name, default).split(":")
    return int(h), int(m)


def has_claude() -> bool:
    return bool(env("ANTHROPIC_API_KEY") or env("ANTHROPIC_AUTH_TOKEN"))
