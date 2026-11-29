# Training Optimization

A personal training, nutrition and recovery app for Ironman preparation. It runs on your Mac and you use it in the browser. Everything is shown in US units: miles and yards, pace per mile and per 100 yd, pounds, feet and inches, and fluid ounces. Data is stored in metric internally.

![Today: race countdown, form gauge, recovery tiles, daily reports, training and fuel](docs/screenshots/today.png)

| Training plan | Trends |
|---|---|
| ![Plan calendar with sessions like "Bike - 40 mi · Endurance · 2h 20m"](docs/screenshots/plan.png) | ![Fitness/fatigue/form, weekly hours by sport, HRV, resting HR, sleep, weight](docs/screenshots/trends.png) |

![Nutrition: calories and macros against training-based targets](docs/screenshots/nutrition.png)

*Screenshots use generated demo data, not a real athlete's data.*

- **Garmin Connect**, through Garmin's official Personal API key: activities, HRV, resting HR, sleep, body battery, stress, steps and weight sync automatically.
- **Cronometer**: daily macros, micronutrients and individual foods come in from CSV exports (the Downloads folder is watched), with optional automatic download.
- **Claude as coach**:
  - Builds your schedule toward race day.
  - Replies to your comments and adjusts the plan when you report schedule changes, fatigue or niggles.
  - Writes a **summary every evening** and a **goals brief every morning**.
- **Push notifications** reach your phone through [ntfy](https://ntfy.sh).
- **Dashboards**:
  - Fitness, fatigue and form (CTL/ATL/TSB), with a projection from the plan
  - Weekly hours by sport
  - HRV, resting HR, sleep and weight trends
  - Calories, carbs and protein against targets that follow your training load
  - **Custom nutrition goals**: carbs per training-day type, protein, minimum fat, a calorie adjustment, goal weight and food preferences. You can edit them on the Nutrition tab or ask the coach to change them.
  - Micronutrient coverage

## Setup

You need Python 3.10 or newer.

```bash
python3 -m venv .venv
```
```bash
.venv/bin/pip install -r requirements.txt
```
```bash
cp .env.example .env
```

Then edit `.env`:

| Setting | What to put |
|---|---|
| `ANTHROPIC_API_KEY` | Your key from console.anthropic.com. Without it, a simpler rule-based coach is used. |
| `NTFY_TOPIC` | A long random name such as `ironman-7f3k2q9x`. Install the ntfy app on your phone and subscribe to the same topic. Anyone who knows the topic can read the notifications, so make it hard to guess. |
| `MORNING_TIME` / `EVENING_TIME` | Fallback times for the brief and the summary (06:00 and 21:00). Normally you set them in **Settings → Daily reports**, and changes there take effect immediately. |

### 1. Connect Garmin (one time)

**Recommended: the official Personal API key.**

1. Go to https://connect.garmin.com/app/settings/personalApiToken, select **Create Key**, and choose an expiry (30 days to 1 year). Copy the key: Garmin shows it only once.
2. Run this command and paste the key when it asks (typing is hidden):

   ```bash
   .venv/bin/python -m trainer.cli garmin-key
   ```

   The key is stored in the macOS Keychain, not in a file. Every day the app swaps it for a 24-hour access token.

3. Import your history:

   ```bash
   .venv/bin/python -m trainer.cli backfill --days 120
   ```

Garmin emails you about a week before the key expires. When it does, create a new key and run `garmin-key` again. The Personal API doesn't provide **training readiness**, so that field stays empty; everything else syncs. Garmin hasn't documented the exact response fields, so if any number shows up blank, run `.venv/bin/python -m trainer.cli garmin-check`. It prints the structure of each response without your actual data, so it's safe to share for fixing the mapping.

**Fallback: email and password.** `python -m trainer.cli garmin-login` uses the unofficial login method instead. Only the session tokens are saved. It's used only when no Personal API key is saved.

### 2. Cronometer

**CSV (always works):** in Cronometer on the web, go to *More → Account → Export Data*. Download **Servings** and **Daily Nutrition** for the recent days. Files that land in `~/Downloads` are imported within 5 minutes. You can also drag them onto the Nutrition tab.

**Auto-sync (optional):**

```bash
.venv/bin/python -m trainer.cli cronometer-login
```

This saves your Cronometer login in the macOS Keychain and downloads your data every evening before the summary. It uses Cronometer's undocumented web protocol, so a Cronometer update can break it. If it breaks, the error appears under Settings → Recent sync activity, and the CSV route still works. Cronometer allows about 10 exports a day, and each sync uses 2.

### 3. Fill in your profile

Start the app:

```bash
.venv/bin/python -m trainer.cli serve
```

Open http://localhost:8000. Under **Settings**, enter:
- race date
- weight
- FTP, threshold HR, swim CSS and run threshold pace
- weekly hours available
- rest day (or "No rest day"), long-ride day and long-run day
- what time your morning brief and day summary arrive
- goals and injury history

Then go to **Plan → Generate plan**.

### 4. Run it automatically

The morning and evening jobs only run while the app is running:

```bash
scripts/install_launchd.sh
```

This starts the app at login and keeps it running. Jobs missed while the Mac was asleep run when it wakes, within 3 hours, or at the next start.

To open the dashboard from your phone on home Wi-Fi, set `DASHBOARD_PASSWORD` in `.env`, then run `scripts/install_launchd.sh --lan`. Open `http://<your-mac's-name>.local:8000` with username `athlete`, and set `DASHBOARD_URL` to that address so notifications link to it.

## Try it with demo data first

```bash
.venv/bin/python -m trainer.cli demo
```

This loads 120 days of made-up training, wellness and nutrition data. Remove it before connecting real accounts:

```bash
.venv/bin/python -m trainer.cli clear-demo
```

## Commands

`python -m trainer.cli <command>`:

| Command | What it does |
|---|---|
| `serve` | Dashboard and scheduler |
| `sync --days 3` | Garmin sync plus Cronometer CSV import |
| `plan --days 14 --instructions "..."` | Build or rebuild the plan |
| `morning --send` / `evening --send` | Write a report now and push it |
| `test-push` | Check that ntfy works |
| `import file.csv` | Import a Cronometer export |

## How the numbers work

- **TSS** per activity:
  - Bike: normalized power ÷ FTP when power is available.
  - Swim: pace ÷ CSS.
  - Otherwise: average HR ÷ threshold HR.
- **CTL** is the 42-day average load (fitness) and **ATL** the 7-day average (fatigue). **TSB** = CTL − ATL (form).
- **Daily fuel targets** scale carbs with the day's training:
  - Carbs: 4 g/kg on rest days, up to 10 g/kg on very hard days.
  - Protein: 2 g/kg.
  - Calories: BMR × 1.35 plus training calories.
  - Sodium and fluid scale with training time.
- **Recovery flags**:
  - HRV more than 10% below your 4-week average
  - Resting HR more than 5 bpm above your 4-week average
  - Less than 6.5 h sleep
  - TSB below −30

All data stays on your Mac in `~/Library/Application Support/TrainingOptimization/` (kept outside Documents so iCloud sync can't interfere with the live database). Logs: `~/Library/Logs/training-optimizer.log`. The only data that leaves it:
- Context sent to Claude when a plan or report is written.
- The short notification text sent through ntfy.
