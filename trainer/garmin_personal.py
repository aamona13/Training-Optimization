"""Garmin Connect Personal API (official, key-based).

Create a key at https://connect.garmin.com/app/settings/personalApiToken and save it with
`python -m trainer.cli garmin-key` (stored in the macOS Keychain, never in a file).
The key is exchanged for a 24-hour bearer token, cached in data/garmin_personal_token.json.

Endpoint paths follow Garmin's official client (github.com/garmin/connect-personal-api-python).
Garmin doesn't document response field names, so parsing below is tolerant and the raw JSON is
kept; run `python -m trainer.cli garmin-check` to see the shapes your account returns.
"""
import base64
import json
import os
import time

import requests

from .config import DATA_DIR, KEYRING_SERVICE

BASE = os.getenv("GARMIN_PERSONAL_API_BASE_URL", "https://personal.connectapi.garmin.com").rstrip("/")
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
TOKEN_CACHE = DATA_DIR / "garmin_personal_token.json"
KEY_NAME = "garmin_personal_api_key"


def save_key(key: str):
    import keyring

    keyring.set_password(KEYRING_SERVICE, KEY_NAME, key.strip())
    TOKEN_CACHE.unlink(missing_ok=True)


def get_key() -> str | None:
    env = os.getenv("GARMIN_API_KEY", "").strip()
    if env:
        return env
    try:
        import keyring

        return keyring.get_password(KEYRING_SERVICE, KEY_NAME)
    except Exception:
        return None


def has_key() -> bool:
    return bool(get_key())


def _jwt_exp(token: str) -> float:
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return float(json.loads(base64.urlsafe_b64decode(payload))["exp"])


class PersonalClient:
    def __init__(self):
        self.key = get_key()
        if not self.key:
            raise RuntimeError("No Garmin Personal API key. Run: python -m trainer.cli garmin-key")
        self.s = requests.Session()
        self._token = None

    def token(self) -> str:
        if self._token:
            return self._token
        try:
            cached = json.loads(TOKEN_CACHE.read_text())
            if cached["expires_at"] - time.time() > 3600:
                self._token = cached["access_token"]
                return self._token
        except Exception:
            pass
        r = self.s.post(BASE + TOKEN_PATH, headers={"Accept": "*/*", "Authorization": f"ApiKey {self.key}"}, timeout=30)
        if r.status_code in (401, 403):
            raise RuntimeError("Garmin rejected the Personal API key (expired or deleted?). Create a new one and run: python -m trainer.cli garmin-key")
        r.raise_for_status()
        tok = r.text.strip().strip('"')
        TOKEN_CACHE.write_text(json.dumps({"access_token": tok, "expires_at": _jwt_exp(tok)}))
        os.chmod(TOKEN_CACHE, 0o600)
        self._token = tok
        return tok

    def get(self, path: str, **params):
        params = {k: v for k, v in params.items() if v is not None}
        refreshed = False
        for attempt in range(5):
            r = self.s.get(BASE + path, params=params, timeout=60,
                           headers={"Accept": "application/json", "Authorization": f"Bearer {self.token()}"})
            if r.status_code == 401 and not refreshed:  # token revoked early: get a fresh one once
                refreshed = True
                self._token = None
                TOKEN_CACHE.unlink(missing_ok=True)
                continue
            if r.status_code == 429 or r.status_code >= 500:  # rate limited / transient: back off and retry
                wait = float(r.headers.get("Retry-After") or 0) or 5 * (attempt + 1)
                time.sleep(min(wait, 60))
                continue
            if r.status_code in (204, 404) or not r.content:
                return None
            r.raise_for_status()
            return r.json()
        r.raise_for_status()
        raise RuntimeError(f"Garmin kept failing for {path} (HTTP {r.status_code})")

    # --- endpoints (paths from Garmin's official client) ---
    def activities(self, start: str, end: str) -> list[dict]:
        out, offset = [], 0
        while True:
            page = self.get("/activitylist-service/activities/search/activities", start=offset, limit=100, startDate=start, endDate=end) or []
            out += page
            if len(page) < 100:
                return out
            offset += 100

    def daily_summaries(self, start: str, end: str):
        return self.get("/usersummary-service/v2/dailysummaries", startDate=start, endDate=end)

    def body_battery(self, start: str, end: str):
        return self.get("/wellness-service/wellness/bodyBattery/reports/daily", startDate=start, endDate=end)

    def heart_rate(self, day: str):
        return self.get("/wellness-service/wellness/dailyHeartRate", date=day)

    def sleep(self, day: str):
        return self.get("/sleep-service/sleep/dailySleep", date=day)

    def sleep_range(self, start: str, end: str):
        return self.get("/sleep-service/sleep/dailySleepSummariesByDate", startDate=start, endDate=end)

    def hrv_range(self, start: str, end: str):
        return self.get(f"/hrv-service/hrv/daily/{start}/{end}")

    def hrv(self, day: str):
        return self.get(f"/hrv-service/hrv/{day}")

    def weight(self, start: str, end: str):
        return self.get(f"/weight-service/weight/range/{start}/{end}", includeAll="true")

    def vo2max(self, start: str, end: str):
        return self.get(f"/metrics-service/metrics/maxmet/daily/{start}/{end}")

    def stress(self, start: str, end: str):
        return self.get(f"/usersummary-service/stats/stress/daily/{start}/{end}")

    def steps(self, start: str, end: str):
        return self.get(f"/usersummary-service/stats/steps/daily/{start}/{end}")
