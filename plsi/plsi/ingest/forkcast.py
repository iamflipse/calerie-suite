"""Reads the Forkcast calorie tracker's database (read-only; set FORKCAST_DATA): calories and protein eaten, weight, steps, exercise minutes,
and which supplements were ticked off each day."""
import os, sqlite3
from .. import db

_DEFAULT_FORKCAST = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "forkcast", "data"))
ROOT = os.environ.get("FORKCAST_DATA", _DEFAULT_FORKCAST)


def ingest(c, pid, profile_id=1):
    path = os.path.join(ROOT, "profiles", str(profile_id), "cal.db")
    if not os.path.exists(path): return {"rows": 0, "error": f"no Forkcast data at {path}"}
    f = sqlite3.connect(f"file:{path}?mode=ro", uri=True); rows = []
    for day, kcal, prot in f.execute("SELECT day, SUM(kcal*COALESCE(servings,1)), SUM(protein*COALESCE(servings,1)) FROM meals GROUP BY day"):
        if kcal and kcal >= 600:                   # a day with only a snack logged is not a full day's intake
            rows += [(day, "kcal_in", round(kcal, 1)), (day, "protein_g", round(prot or 0, 1))]
    for day, kg in f.execute("SELECT day, kg FROM weights"): rows.append((day, "weight_kg", kg))
    for day, s in f.execute("SELECT day, steps FROM steps"): rows.append((day, "steps", s))
    for day, m in f.execute("SELECT day, SUM(minutes) FROM exercises GROUP BY day"):
        if m: rows.append((day, "exercise_min", m))
    supp = {}
    try:
        for day, name in f.execute("SELECT l.day, s.name FROM supplement_log l JOIN supplements s ON s.id=l.supp_id WHERE l.taken=1"):
            supp.setdefault(day, []).append(name)
    except sqlite3.Error:
        pass
    for day, names in supp.items(): rows.append((day, "supplements_taken", len(names)))
    db.put_daily(c, pid, rows, "forkcast"); c.commit()
    return {"rows": len(rows), "days_with_food": sum(1 for r in rows if r[1] == "kcal_in")}
