"""Import a MyNetDiary website export (Analysis > Data Export, Excel .xls).

Only the 'Food' sheet is used (one row per logged food, ~110 nutrient columns).
Exercise / steps / heart-rate sheets duplicate Garmin data and are skipped.
Days that already have Cronometer data are left alone: Cronometer wins.
"""
import json
import re

from . import db

SKIP = ("food grade", "diabetes carb count")
RENAME = {  # MyNetDiary name -> name used across the app (matches Cronometer's naming)
    "calories": "Energy", "total fat": "Fat", "total carbs": "Carbs", "net carbs": "Net Carbs", "protein": "Protein",
    "dietary fiber": "Fiber", "vitamin b-12": "B12", "vitamin b-6": "B6", "folate dfe": "Folate", "folate": "Food folate",
    "folic acid": "Folic acid", "omega-3s": "Omega-3", "omega-3 ala": "ALA (omega-3)", "omega-3 epa": "EPA (omega-3)",
    "omega-3 dha": "DHA (omega-3)", "omega-6s": "Omega-6", "omega-6 la": "LA (omega-6)", "omega-9 ea": "EA (omega-9)",
}
UNIT = {"cals": "kcal", "mcg": "µg", "iu": "IU"}


def _col(header: str):
    """'Vitamin D, iu' -> ('Vitamin D (IU)', factor) or None to skip."""
    if "," not in header:
        return None
    name, unit = (x.strip() for x in header.rsplit(",", 1))
    if not unit or name.lower().startswith(SKIP):
        return None
    factor = 1.0
    if name.lower() == "omega-3s" and unit == "mg":  # targets are in grams
        unit, factor = "g", 0.001
    return f"{RENAME.get(name.lower(), name)} ({UNIT.get(unit.lower(), unit)})", factor


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def import_xls(path: str | None = None, data: bytes | None = None) -> str:
    import xlrd

    book = xlrd.open_workbook(filename=path, file_contents=data)
    try:
        sh = book.sheet_by_name("Food")
    except xlrd.biffh.XLRDError:
        raise ValueError("No 'Food' sheet found. Export from MyNetDiary's website: Analysis > Data Export (Excel).")
    hdr = [str(sh.cell_value(0, c)) for c in range(sh.ncols)]
    idx = {h.split(",")[0].strip().lower(): i for i, h in enumerate(hdr)}
    for need in ("date & time", "meal", "name", "amount"):
        if need not in idx:
            raise ValueError(f"Unexpected MyNetDiary format (missing '{need}' column)")
    cols = [(i, *_col(h)) for i, h in enumerate(hdr) if i > 4 and _col(h)]

    by_day: dict[str, list[dict]] = {}
    for r in range(1, sh.nrows):
        dt = sh.cell_value(r, idx["date & time"])
        if not isinstance(dt, float):
            continue
        when = xlrd.xldate_as_datetime(dt, book.datemode)
        nutr = {}
        for i, key, factor in cols:
            v = _num(sh.cell_value(r, i))
            if v is not None:
                nutr[key] = round(v * factor, 4)
        by_day.setdefault(when.date().isoformat(), []).append({
            "time": when.strftime("%H:%M") if (when.hour or when.minute) else "",
            "meal": str(sh.cell_value(r, idx["meal"])), "food": str(sh.cell_value(r, idx["name"])).strip(),
            "amount": str(sh.cell_value(r, idx["amount"])), "nutrients": nutr,
        })

    cron_days = {r["date"] for r in db.rows("SELECT date FROM daily_nutrition WHERE source='cronometer'")}
    imported = skipped = foods = 0
    with db.db() as c:
        for day, items in sorted(by_day.items()):
            if day in cron_days:
                skipped += 1
                continue
            c.execute("DELETE FROM food_servings WHERE date=? AND source='mynetdiary'", (day,))
            totals: dict[str, float] = {}
            for it in items:
                n = it["nutrients"]
                c.execute("INSERT INTO food_servings(date,time,meal,food,amount,kcal,carbs_g,protein_g,fat_g,nutrients,source) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,'mynetdiary')",
                          (day, it["time"], it["meal"], it["food"], it["amount"], n.get("Energy (kcal)"), n.get("Carbs (g)"),
                           n.get("Protein (g)"), n.get("Fat (g)"), json.dumps(n)))
                for k, v in n.items():
                    totals[k] = totals.get(k, 0) + v
                foods += 1
            totals = {k: round(v, 3) for k, v in totals.items()}
            c.execute("INSERT OR REPLACE INTO daily_nutrition(date,kcal,carbs_g,protein_g,fat_g,fiber_g,sodium_mg,potassium_mg,nutrients,source) "
                      "VALUES (?,?,?,?,?,?,?,?,?,'mynetdiary')",
                      (day, totals.get("Energy (kcal)"), totals.get("Carbs (g)"), totals.get("Protein (g)"), totals.get("Fat (g)"),
                       totals.get("Fiber (g)"), totals.get("Sodium (mg)"), totals.get("Potassium (mg)"), json.dumps(totals)))
            imported += 1
    msg = f"MyNetDiary: {foods} foods over {imported} days" + (f" ({skipped} days skipped, already in Cronometer)" if skipped else "")
    db.log_sync("mynetdiary", "ok", msg)
    return msg


def looks_like(filename: str, data: bytes) -> bool:
    return bool(re.search(r"\.xlsx?$", filename or "", re.I)) and data[:4] == b"\xd0\xcf\x11\xe0"
