"""Daily exports from Oura, Whoop, Garmin, Fitbit and similar: one row per day, columns recognised by name."""
import csv, io, re
from .. import db
from .labs import parse_date, num

# metric: [column-name patterns]. A value in seconds or minutes is converted to hours for sleep, minutes for exercise.
COLS = {
 "steps": [r"^steps$", r"^total steps", r"^step count"], "rhr": [r"resting heart rate", r"^resting hr", r"lowest resting heart rate", r"^rhr"],
 "hrv": [r"heart rate variability", r"^average hrv", r"^hrv", r"rmssd"], "sleep_h": [r"total sleep duration", r"asleep duration", r"^sleep duration", r"minutes ?asleep", r"total sleep time", r"^hours of sleep", r"^sleep time"],
 "sleep_deep_h": [r"deep sleep duration", r"deep \(sws\) duration", r"minutes deep", r"^deep sleep"], "sleep_rem_h": [r"rem sleep duration", r"rem duration", r"minutes rem", r"^rem sleep"],
 "sleep_score": [r"^sleep score", r"sleep performance"], "readiness": [r"readiness score", r"recovery score", r"body battery"],
 "strain": [r"day strain", r"^strain", r"activity score"], "active_kcal": [r"active calories", r"activity burn", r"^active kcal", r"calories burned"],
 "vo2max": [r"vo2 ?max"], "weight_kg": [r"^weight"], "body_fat_pct": [r"body fat"], "resp_rate": [r"respiratory rate", r"breathing rate"],
 "spo2": [r"spo2", r"blood oxygen"], "exercise_min": [r"intensity minutes", r"minutes very active", r"exercise minutes", r"^active minutes"],
 "distance_km": [r"^distance"], "temp_dev_c": [r"temperature deviation", r"skin temp"], "kcal_in": [r"calories (in|consumed|eaten)", r"^energy \(kcal\)"],
}
DATE_COLS = ["date", "day", "calendar date", "summary_date", "cycle start time", "timestamp", "datetime", "start", "date_of_sleep", "sleep date"]


def ingest(c, pid, text, source="csv"):
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    rows = [r for r in rows if any(x.strip() for x in r)]
    if len(rows) < 2: return {"rows": 0, "error": "empty file"}
    head = [h.strip() for h in rows[0]]; low = [h.lower() for h in head]
    di = next((i for i, h in enumerate(low) if h in DATE_COLS or h.startswith("date")), None)
    if di is None: return {"rows": 0, "error": "no date column found (looked for: date, day, calendar date...)"}
    mapping = {}
    for metric, pats in COLS.items():
        for i, h in enumerate(low):
            if i != di and i not in mapping.values() and any(re.search(p, h) for p in pats):
                mapping[metric] = i; break
    if not mapping: return {"rows": 0, "error": "no known columns found", "columns": head}
    out = []
    for r in rows[1:]:
        day = parse_date(r[di]) if di < len(r) else None
        if not day: continue
        for metric, i in mapping.items():
            v = num(r[i]) if i < len(r) else None
            if v is None: continue
            h = low[i]
            if metric.startswith("sleep") and metric != "sleep_score":
                if "sec" in h or v > 1500: v /= 3600          # seconds
                elif "min" in h or v > 24: v /= 60            # minutes
            if metric == "weight_kg" and ("lb" in h or v > 150): v *= 0.45359237
            if metric == "distance_km" and ("mi" in h and "min" not in h): v *= 1.609344
            if metric == "distance_km" and ("(m)" in h or v > 200): v /= 1000
            out.append((day, metric, round(v, 3)))
    db.put_daily(c, pid, out, source); c.commit()
    days = sorted({d for d, _, _ in out})
    return {"rows": len(out), "columns_used": {m: head[i] for m, i in mapping.items()},
            "columns_ignored": [h for i, h in enumerate(head) if i != di and i not in mapping.values()],
            "from": days[0] if days else None, "to": days[-1] if days else None}


def guess_source(text):
    t = text[:2000].lower()
    for k in ("oura", "whoop", "garmin", "fitbit"):
        if k in t: return k
    if "readiness score" in t: return "oura"
    if "day strain" in t or "recovery score" in t: return "whoop"
    if "body battery" in t: return "garmin"
    return "csv"
