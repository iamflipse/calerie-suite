"""Apple Health export (export.zip or export.xml from the Health app: profile picture > Export All Health Data).
The file can be several gigabytes, so it is read as a stream and only daily totals are kept."""
import zipfile, io
from collections import defaultdict
from xml.etree.ElementTree import iterparse
from .. import db

P = "HKQuantityTypeIdentifier"
# type -> (metric, how to combine a day's records, multiplier)
Q = {
 P + "StepCount": ("steps", "sum", 1), P + "ActiveEnergyBurned": ("active_kcal", "sum", 1), P + "BasalEnergyBurned": ("basal_kcal", "sum", 1),
 P + "AppleExerciseTime": ("exercise_min", "sum", 1), P + "DistanceWalkingRunning": ("distance_km", "sum", 1),
 P + "FlightsClimbed": ("flights", "sum", 1), P + "TimeInDaylight": ("daylight_min", "sum", 1),
 P + "DietaryEnergyConsumed": ("kcal_in", "sum", 1), P + "DietaryProtein": ("protein_g", "sum", 1),
 P + "RestingHeartRate": ("rhr", "mean", 1), P + "HeartRateVariabilitySDNN": ("hrv", "mean", 1), P + "VO2Max": ("vo2max", "mean", 1),
 P + "WalkingHeartRateAverage": ("walking_hr", "mean", 1), P + "RespiratoryRate": ("resp_rate", "mean", 1),
 P + "OxygenSaturation": ("spo2", "mean", 100), P + "BodyMass": ("weight_kg", "last", 1), P + "BodyFatPercentage": ("body_fat_pct", "last", 100),
 P + "LeanBodyMass": ("lean_kg", "last", 1), P + "BloodPressureSystolic": ("bp_sys", "mean", 1), P + "BloodPressureDiastolic": ("bp_dia", "mean", 1),
 P + "BloodGlucose": ("glucose_cgm", "mean", 1), P + "AppleSleepingWristTemperature": ("wrist_temp_c", "mean", 1),
 P + "WalkingSpeed": ("walking_speed", "mean", 1), P + "BodyMassIndex": ("bmi", "last", 1),
}
UNIT_FIX = {("weight_kg", "lb"): 0.45359237, ("lean_kg", "lb"): 0.45359237, ("distance_km", "mi"): 1.609344, ("distance_km", "m"): 0.001,
            ("active_kcal", "kJ"): 0.239006, ("basal_kcal", "kJ"): 0.239006, ("kcal_in", "kJ"): 0.239006, ("glucose_cgm", "mmol<180.1558800000541>/L"): 18.016,
            ("walking_speed", "mi/hr"): 1.609344, ("wrist_temp_c", "degF"): None}
ASLEEP = {"HKCategoryValueSleepAnalysisAsleep", "HKCategoryValueSleepAnalysisAsleepUnspecified", "HKCategoryValueSleepAnalysisAsleepCore",
          "HKCategoryValueSleepAnalysisAsleepDeep", "HKCategoryValueSleepAnalysisAsleepREM"}


def _secs(a, b):
    from datetime import datetime
    f = "%Y-%m-%d %H:%M:%S %z"
    return (datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds()


def read(stream):
    """-> {(day, metric): value}. Sums are taken per source and the largest source is kept, because an iPhone and a
    Watch both record steps and energy for the same hours and adding them would count twice."""
    sums = defaultdict(lambda: defaultdict(float)); means = defaultdict(list); last = {}; sleep = defaultdict(lambda: defaultdict(float))
    workouts = defaultdict(float); n = 0
    for _, el in iterparse(stream, events=("end",)):
        tag = el.tag
        if tag == "Record":
            t = el.get("type"); n += 1
            if t in Q:
                metric, how, mult = Q[t]
                try: v = float(el.get("value"))
                except (TypeError, ValueError): el.clear(); continue
                fx = UNIT_FIX.get((metric, el.get("unit")))
                if fx: v *= fx
                if metric == "wrist_temp_c" and el.get("unit") == "degF": v = (v - 32) / 1.8
                if metric in ("spo2", "body_fat_pct") and v > 1.5: mult = 1      # already a percentage
                v *= mult; day = (el.get("startDate") or "")[:10]
                if how == "sum": sums[(day, metric)][el.get("sourceName") or ""] += v
                elif how == "mean": means[(day, metric)].append(v)
                else: last[(day, metric)] = v
            elif t == "HKCategoryTypeIdentifierSleepAnalysis" and el.get("value") in ASLEEP:
                try: h = _secs(el.get("startDate"), el.get("endDate")) / 3600
                except Exception: h = 0
                day = (el.get("endDate") or "")[:10]; src = el.get("sourceName") or ""
                sleep[(day, "sleep_h")][src] += h
                if el.get("value").endswith("Deep"): sleep[(day, "sleep_deep_h")][src] += h
                if el.get("value").endswith("REM"): sleep[(day, "sleep_rem_h")][src] += h
            el.clear()
        elif tag == "Workout":
            try: workouts[(el.get("startDate") or "")[:10]] += float(el.get("duration") or 0) * (60 if el.get("durationUnit") == "hr" else 1)
            except ValueError: pass
            el.clear()
        elif tag in ("Correlation", "ActivitySummary", "ClinicalRecord"):
            el.clear()
    out = {}
    for k, by in list(sums.items()) + list(sleep.items()): out[k] = max(by.values())
    for k, v in means.items(): out[k] = sum(v) / len(v)
    out.update(last)
    for day, mins in workouts.items(): out[(day, "workout_min")] = mins
    return out, n


def ingest(c, pid, path):
    if zipfile.is_zipfile(path):
        z = zipfile.ZipFile(path)
        name = next((n for n in z.namelist() if n.endswith("export.xml") or n.endswith("Export.xml")), None)
        if not name: return {"rows": 0, "error": "no export.xml inside the zip"}
        stream = z.open(name)
    else:
        stream = open(path, "rb")
    data, n = read(stream)
    rows = [(d, m, round(v, 3)) for (d, m), v in data.items() if d and (m not in ("sleep_h",) or 0.5 <= v <= 20)]
    db.put_daily(c, pid, rows, "apple"); c.commit()
    days = sorted({d for d, _, _ in rows})
    return {"rows": len(rows), "records": n, "metrics": sorted({m for _, m, _ in rows}), "from": days[0] if days else None, "to": days[-1] if days else None}
