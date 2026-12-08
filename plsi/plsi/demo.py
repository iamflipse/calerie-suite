"""Synthetic test data. NOT real health data: made-up numbers for a made-up 52-year-old, used to prove the importers
and the statistics work. It lives in its own vault (data/demo/) and never mixes with a real profile."""
import os, random, math, csv, zipfile
from datetime import date, timedelta

DOB = "1973-06-15"
DRAWS = ["2022-03-10", "2022-11-02", "2023-05-18", "2023-12-06", "2024-06-20", "2025-01-15", "2025-08-07", "2026-02-12", "2026-09-24"]


def panel(i, rng):
    """Markers drift worse for the first five draws, then improve after a lifestyle change (draw 5 onward)."""
    worse = min(i, 4); better = max(0, i - 4)
    n = lambda mu, sd: round(rng.gauss(mu, sd), 2)
    return {
        "Glucose": (n(94 + 2.5 * worse - 3 * better, 2), "mg/dL"), "Hemoglobin A1c": (n(5.4 + 0.07 * worse - 0.08 * better, .05), "%"),
        "Insulin": (n(7 + 1.2 * worse - 1.3 * better, .6), "uIU/mL"), "Albumin": (n(4.4 - 0.03 * worse + 0.04 * better, .08), "g/dL"),
        "Creatinine": (n(0.98, .04), "mg/dL"), "hs-CRP": (max(0.2, n(1.2 + 0.45 * worse - 0.5 * better, .2)), "mg/L"),
        "Alkaline Phosphatase": (n(72 + 2 * worse - 2 * better, 3), "U/L"), "WBC": (n(6.1 + 0.2 * worse - 0.25 * better, .3), "Thousand/uL"),
        "Lymphocytes": (n(30 - 0.8 * worse + 1.0 * better, 1.2), "%"), "MCV": (n(90, .8), "fL"), "RDW": (n(13.1 + 0.12 * worse - 0.15 * better, .12), "%"),
        "Cholesterol, Total": (n(205 + 4 * worse - 6 * better, 6), "mg/dL"), "LDL Cholesterol": (n(128 + 4 * worse - 6 * better, 5), "mg/dL"),
        "HDL Cholesterol": (n(48 - worse + 1.5 * better, 2), "mg/dL"), "Triglycerides": (n(140 + 10 * worse - 14 * better, 10), "mg/dL"),
        "ALT": (n(28 + 2 * worse - 2 * better, 3), "U/L"), "Vitamin D, 25-Hydroxy": (n(31 + 2 * better, 3), "ng/mL"), "TSH": (n(2.1, .3), "mIU/L"),
    }


def make(out):
    """Writes the same person's history four ways, to exercise every importer."""
    os.makedirs(out, exist_ok=True); rng = random.Random(42)
    panels = [panel(i, rng) for i in range(len(DRAWS))]
    # 1. long CSV: draws 0-3
    with open(os.path.join(out, "labs-2022-2023.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["Date", "Test", "Result", "Units"])
        for d, p in zip(DRAWS[:4], panels[:4]):
            for k, (v, u) in p.items(): w.writerow([date.fromisoformat(d).strftime("%m/%d/%Y"), k, v, u])
    # 2. wide CSV with units in the headers: draws 4-5; glucose given in mmol/L to exercise conversion
    with open(os.path.join(out, "labs-2024-2025-wide.csv"), "w", newline="") as f:
        w = csv.writer(f); keys = list(panels[0])
        w.writerow(["Date"] + [f"{k} ({'mmol/L' if k == 'Glucose' else panels[0][k][1]})" for k in keys])
        for d, p in zip(DRAWS[4:6], panels[4:6]):
            w.writerow([d] + [round(p[k][0] / 18.016, 2) if k == "Glucose" else p[k][0] for k in keys])
    # 3. two PDFs in the two common layouts: draws 6-7 (Quest-like) and 8 (Labcorp-like)
    import fitz
    for d, p, style in list(zip(DRAWS[6:8], panels[6:8], ["quest"] * 2)) + [(DRAWS[8], panels[8], "labcorp")]:
        doc = fitz.open(); page = doc.new_page(); y = 60
        hdr = ["DEMO LABORATORY (synthetic report, not a real patient)", "Patient: DEMO, PERSON    DOB: 06/15/1973    Sex: M",
               f"Collected: {date.fromisoformat(d).strftime('%m/%d/%Y')} 07:42    Reported: {date.fromisoformat(d).strftime('%m/%d/%Y')}", ""]
        for h in hdr: page.insert_text((40, y), h, fontname="cour", fontsize=9); y += 13
        page.insert_text((40, y), "Test Name                        Result   Flag  Reference Range   Units" if style == "quest"
                         else "TESTS                            RESULT   FLAG  UNITS        REFERENCE INTERVAL", fontname="cour", fontsize=9); y += 13
        for k, (v, u) in p.items():
            name = k.upper() if style == "quest" else k
            if style == "labcorp": u = {"Thousand/uL": "x10E3/uL"}.get(u, u)
            line = f"{name:<32} {v:<8}       {'65-99':<16}  {u}" if style == "quest" else f"{name:<32} {v:<8}       {u:<12} {'65-99'}"
            page.insert_text((40, y), line, fontname="cour", fontsize=9); y += 13
        doc.save(os.path.join(out, f"report-{d}-{style}.pdf"))
    # 4. Apple Health export.zip: three years of days. A walking habit starts 2024-07-01 (steps up, RHR down, HRV up).
    start, end, change = date(2023, 10, 1), date(2026, 11, 15), date(2024, 7, 1)
    f = lambda d: d.strftime("%Y-%m-%d")
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<HealthData locale="en_US">']
    rec = lambda t, unit, v, d, h0=8, h1=9, src="Demo Watch", extra="": lines.append(
        f'<Record type="{t}" sourceName="{src}" unit="{unit}" startDate="{f(d)} {h0:02d}:00:00 -0700" endDate="{f(d)} {h1:02d}:00:00 -0700" value="{v}"{extra}/>')
    d = start; prev_steps = 6000
    while d <= end:
        on = d >= change; ramp = min(1, max(0, (d - change).days / 120)) if on else 0
        steps = max(800, rng.gauss(5600 + 4200 * ramp, 1500)); sleep = max(4.5, rng.gauss(6.6 + 0.5 * ramp, 0.7))
        # yesterday's steps nudge today's HRV: a real lagged effect for the discovery test to find
        hrv = max(15, rng.gauss(38 + 9 * ramp + (prev_steps - 6000) / 400, 4)); rhr = rng.gauss(64 - 6 * ramp, 2)
        P = "HKQuantityTypeIdentifier"
        rec(P + "StepCount", "count", int(steps * 0.6), d, 8, 12); rec(P + "StepCount", "count", int(steps * 0.4), d, 13, 19)
        rec(P + "StepCount", "count", int(steps * 0.55), d, 8, 19, src="Demo iPhone")          # overlapping phone source: must not be added
        rec(P + "RestingHeartRate", "count/min", round(rhr, 1), d); rec(P + "HeartRateVariabilitySDNN", "ms", round(hrv, 1), d, 3, 4)
        rec(P + "ActiveEnergyBurned", "Cal", round(steps * 0.045, 1), d); rec(P + "AppleExerciseTime", "min", int(max(0, rng.gauss(18 + 25 * ramp, 10))), d)
        rec(P + "TimeInDaylight", "min", int(max(0, rng.gauss(25 + 30 * ramp, 12))), d)
        if d.weekday() == 0: rec(P + "BodyMass", "lb", round(198 - 14 * ramp + rng.gauss(0, 1.2), 1), d)
        if d.day == 1: rec(P + "VO2Max", "mL/min·kg", round(36 + 5 * ramp + rng.gauss(0, .6), 1), d)
        nb = d - timedelta(days=1)
        lines.append(f'<Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="Demo Watch" startDate="{f(nb)} 23:00:00 -0700" endDate="{f(d)} {int(sleep - 1):02d}:{int((sleep % 1) * 60):02d}:00 -0700" value="HKCategoryValueSleepAnalysisAsleepCore"/>')
        prev_steps = steps; d += timedelta(days=1)
    lines.append("</HealthData>")
    with zipfile.ZipFile(os.path.join(out, "export.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("apple_health_export/export.xml", "\n".join(lines))
    # 5. an Oura-style daily CSV for an earlier period
    with open(os.path.join(out, "oura-2023.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["date", "Total Sleep Duration", "Average Resting Heart Rate", "Average HRV", "Steps", "Readiness Score", "Sleep Score"])
        d = date(2023, 1, 1)
        while d < date(2023, 10, 1):
            w.writerow([f(d), int(rng.gauss(6.5, .7) * 3600), round(rng.gauss(65, 2), 1), round(rng.gauss(37, 4), 1), int(rng.gauss(5500, 1500)), int(rng.gauss(74, 8)), int(rng.gauss(72, 8))])
            d += timedelta(days=1)
    return {"panels": panels, "draws": DRAWS, "change": change.isoformat()}


NAME = "Demo (synthetic)"


def load():
    """Loads the made-up person as a clearly labelled profile so the app can be tried before real data arrives."""
    import tempfile, shutil, time
    from . import db
    from .ingest import inbox
    c = db.connect(); remove(c)
    prof = db.profile(c, NAME, dob=DOB, sex="M", maintenance_kcal=2400)
    tmp = tempfile.mkdtemp(prefix="plsi-demo-"); make(tmp); out = []
    try:
        for n in sorted(os.listdir(tmp)): out.append(inbox.import_file(c, prof["id"], os.path.join(tmp, n)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    c.execute("INSERT INTO experiments(profile,name,hypothesis,metric,direction,start,end,baseline_days,registered) VALUES(?,?,?,?,?,?,?,?,?)",
              (prof["id"], "Daily walk", "A daily walk lowers my resting heart rate", "rhr", "down", "2024-11-01", "2025-02-01", 120, int(time.time())))
    c.commit(); return {"profile": NAME, "files": [(r["file"], r.get("rows")) for r in out]}


def remove(c):
    from . import db
    r = c.execute("SELECT id FROM profiles WHERE name=?", (NAME,)).fetchone()
    if not r: return False
    for t in ("labs", "daily", "experiments", "forecasts", "files"): c.execute(f"DELETE FROM {t} WHERE profile=?", (r["id"],))
    c.execute("DELETE FROM profiles WHERE id=?", (r["id"],)); c.commit()
    import shutil
    for d in ("briefs", "research"): shutil.rmtree(os.path.join(db.HOME, d, NAME), ignore_errors=True)
    return True
