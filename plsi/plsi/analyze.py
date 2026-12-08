"""Turns the vault into findings. Everything here is arithmetic on the person's own numbers; nothing is generated."""
import json
from datetime import date, timedelta
import numpy as np
from . import db, markers as mk, clocks, stats

D = date.fromisoformat

# metric: (label, unit, which way is generally better, decimals)
METRICS = {
 "steps": ("Steps", "per day", "up", 0), "exercise_min": ("Exercise", "min/day", "up", 0), "workout_min": ("Workouts", "min/day", "up", 0),
 "active_kcal": ("Active energy", "kcal/day", "up", 0), "daylight_min": ("Time in daylight", "min/day", "up", 0),
 "sleep_h": ("Sleep", "h/night", "range", 2), "sleep_deep_h": ("Deep sleep", "h/night", "up", 2), "sleep_rem_h": ("REM sleep", "h/night", "up", 2),
 "rhr": ("Resting heart rate", "bpm", "down", 1), "hrv": ("Heart rate variability", "ms", "up", 1), "vo2max": ("VO2 max", "mL/kg/min", "up", 1),
 "weight_kg": ("Weight", "kg", "none", 1), "body_fat_pct": ("Body fat", "%", "down", 1), "kcal_in": ("Calories eaten", "kcal/day", "none", 0),
 "protein_g": ("Protein", "g/day", "none", 0), "bp_sys": ("Blood pressure (systolic)", "mmHg", "down", 0), "bp_dia": ("Blood pressure (diastolic)", "mmHg", "down", 0),
 "resp_rate": ("Respiratory rate", "/min", "none", 1), "spo2": ("Blood oxygen", "%", "up", 1), "glucose_cgm": ("Glucose (sensor)", "mg/dL", "down", 0),
 "readiness": ("Readiness / recovery", "score", "up", 0), "sleep_score": ("Sleep score", "score", "up", 0), "strain": ("Strain", "score", "none", 1),
 "walking_hr": ("Walking heart rate", "bpm", "down", 0), "distance_km": ("Distance", "km/day", "up", 1), "supplements_taken": ("Supplements ticked off", "per day", "none", 0),
}
DRIVERS = ["steps", "exercise_min", "workout_min", "daylight_min", "sleep_h", "kcal_in", "protein_g", "active_kcal", "supplements_taken"]
OUTCOMES = ["hrv", "rhr", "sleep_h", "sleep_deep_h", "readiness", "glucose_cgm"]
# The daily order from the message. Thresholds are starting defaults, not medical targets.
ORDER = [("Move", "steps", lambda v: v >= 7000, "7,000+ steps"), ("Sunlight", "daylight_min", lambda v: v >= 20, "20+ min outdoors"),
         ("Sleep", "sleep_h", lambda v: 7 <= v <= 9, "7 to 9 hours")]


def marker_word(key, tr):
    """improving / worsening / steady / too few draws, from the trend's 95% interval and which way is healthier."""
    if not tr.get("enough"): return "too few draws"
    if tr["lo"] <= 0 <= tr["hi"]: return "steady"
    up = tr["slope"] > 0; better = mk.M[key][4]
    if better == "low": return "worsening" if up else "improving"
    if better == "high": return "improving" if up else "worsening"
    lo, hi = mk.M[key][2], mk.M[key][3]; mid = (lo + hi) / 2
    return "improving" if (tr["last"] > mid) != up else "moving away from mid-range"


def _worst(key, s):
    """The least healthy value on record, by the marker's healthier direction (for 'range' markers: farthest from mid-range)."""
    better, lo, hi = mk.M[key][4], mk.M[key][2], mk.M[key][3]
    if better == "low": return list(max(s, key=lambda p: p[1]))
    if better == "high": return list(min(s, key=lambda p: p[1]))
    mid = (lo + hi) / 2
    return list(max(s, key=lambda p: abs(p[1] - mid)))


def blood(c, prof):
    out = []
    for key in mk.M:
        s = db.lab_series(c, prof["id"], key)
        if not s: continue
        tr = stats.trend(s); last_day, last = s[-1]
        out.append({"key": key, "label": mk.M[key][0], "unit": mk.M[key][1], "ref": [mk.M[key][2], mk.M[key][3]], "better": mk.M[key][4],
                    "latest": last, "latest_day": last_day, "flag": mk.flag(key, last), "n": len(s), "first": s[0][1], "first_day": s[0][0],
                    "trend": tr, "word": marker_word(key, tr), "series": s,
                    "previous": s[-2][1] if len(s) > 1 else None, "previous_day": s[-2][0] if len(s) > 1 else None,
                    "since_previous": (last - s[-2][1]) if len(s) > 1 else None,
                    "worst": _worst(key, s)})
    return out


def body(c, prof, today=None):
    out = []
    newest = c.execute("SELECT MAX(day) FROM daily WHERE profile=?", (prof["id"],)).fetchone()[0]
    for m, (label, unit, better, dec) in METRICS.items():
        s = db.series(c, prof["id"], m)
        if len(s) < 7: continue
        end = D(today) if today else D(s[-1][0])
        stale = (D(newest) - D(s[-1][0])).days > 60          # this measure stopped arriving: show it, but not as current
        w = lambda a, b: [v for d, v in s if (end - timedelta(days=a)).isoformat() < d <= (end - timedelta(days=b)).isoformat()]
        recent, prior = w(30, 0), w(120, 30)
        item = {"key": m, "label": label, "unit": unit, "better": better, "decimals": dec, "days": len(s), "from": s[0][0], "to": s[-1][0], "stale": stale,
                "recent_mean": float(np.mean(recent)) if recent else None, "recent_days": len(recent),
                "prior_mean": float(np.mean(prior)) if len(prior) >= 14 else None, "weekly": [(d, round(v, 3)) for d, v, n in stats.weekly(s)]}
        ya = w(395, 365); item["year_ago_mean"] = float(np.mean(ya)) if len(ya) >= 14 else None
        if not stale and item["recent_mean"] is not None and item["prior_mean"] is not None and len(recent) >= 21:
            cmp_ = stats.before_after(s, (end - timedelta(days=29)).isoformat(), end.isoformat(), baseline_days=90,
                                      direction="up" if better in ("up", "range", "none") else "down")
            item["change"] = {k: cmp_.get(k) for k in ("difference", "lo", "hi", "verdict", "effect_size")}
            # a change counts only if it is both statistically clear and not tiny (a third of the usual day-to-day spread)
            real = cmp_.get("verdict") in ("supported", "went the other way") and abs(cmp_.get("effect_size") or 0) >= 0.33
            if not real or better in ("none", "range"): item["word"] = "changed" if real else "steady"
            else: item["word"] = "improving" if cmp_["verdict"] == "supported" else "worsening"
        out.append(item)
    return out


def calories(c, prof, body_items):
    """The CALERIE comparison: average intake against this person's maintenance calories. The trial's participants
    aimed for 25% less and achieved about 12%."""
    k = next((b for b in body_items if b["key"] == "kcal_in"), None)
    if not k or not k["recent_mean"]: return None
    out = {"intake_30d": k["recent_mean"], "days_logged_30d": k["recent_days"], "maintenance": prof["maintenance_kcal"]}
    if prof["maintenance_kcal"]:
        out["pct_below"] = 100 * (1 - k["recent_mean"] / prof["maintenance_kcal"]); out["calerie_achieved_pct"] = 12
    if k["recent_days"] < 20: out["caveat"] = f"only {k['recent_days']} of the last 30 days have food logged, so the average may be off"
    return out


def daily_order(c, prof, today=None):
    out = []
    for name, metric, ok, rule in ORDER:
        s = db.series(c, prof["id"], metric)
        if not s: out.append({"step": name, "rule": rule, "measured": False}); continue
        end = D(today) if today else D(s[-1][0]); recent = [v for d, v in s if d > (end - timedelta(days=30)).isoformat()]
        out.append({"step": name, "rule": rule, "measured": True, "days": len(recent), "hit": sum(1 for v in recent if ok(v)),
                    "pct": round(100 * sum(1 for v in recent if ok(v)) / len(recent)) if recent else None})
    return out


def discoveries(c, prof):
    series = {m: db.series(c, prof["id"], m) for m in set(DRIVERS + OUTCOMES)}
    series = {m: s for m, s in series.items() if len(s) >= 90}
    r = stats.discover(series, DRIVERS, OUTCOMES)
    return {"tested": r["tested"], "confirmed": r["confirmed"]}


def forecasts(c, prof, clock, blood_items):
    """Before each new draw, PLSI writes down what it expects. When the draw arrives, the guess is scored."""
    targets = {"phenoage_delta": [(p["day"], p["delta"]) for p in clock["points"]]}
    for b in blood_items:
        if b["key"] in ("glucose", "hba1c", "crp", "ldl", "hdl", "trig", "rdw", "albumin", "apob", "insulin"): targets[b["key"]] = b["series"]
    pid = prof["id"]
    for target, pts in targets.items():
        for row in c.execute("SELECT * FROM forecasts WHERE profile=? AND target=? AND actual IS NULL", (pid, target)).fetchall():
            later = [(d, v) for d, v in pts if d > row["made"]]
            if later:
                d, v = later[0]; pr = stats.project(json.loads(row["basis"]), d)
                if pr:
                    c.execute("UPDATE forecasts SET for_day=?, predicted=?, lo=?, hi=?, actual=?, actual_day=?, inside=? WHERE id=?",
                              (d, pr["predicted"], pr["lo"], pr["hi"], v, d, int(pr["lo"] <= v <= pr["hi"]), row["id"]))
        for i in range(4, len(pts)):                     # what would PLSI have predicted before each past draw?
            made = pts[i - 1][0]; d, v = pts[i]; pr = stats.project(pts[:i], d)
            if pr:
                c.execute("INSERT OR IGNORE INTO forecasts(profile,target,made,for_day,predicted,lo,hi,basis,actual,actual_day,inside) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (pid, target, made, d, pr["predicted"], pr["lo"], pr["hi"], json.dumps(pts[:i]), v, d, int(pr["lo"] <= v <= pr["hi"])))
        if len(pts) >= 4:
            made = pts[-1][0]; for_day = (D(made) + timedelta(days=182)).isoformat(); pr = stats.project(pts, for_day)
            if pr:
                c.execute("INSERT OR IGNORE INTO forecasts(profile,target,made,for_day,predicted,lo,hi,basis) VALUES(?,?,?,?,?,?,?,?)",
                          (pid, target, made, for_day, pr["predicted"], pr["lo"], pr["hi"], json.dumps(pts)))
    c.commit()
    rows = [dict(r) for r in c.execute("SELECT target,made,for_day,predicted,lo,hi,actual,actual_day,inside FROM forecasts WHERE profile=? ORDER BY made DESC, target", (pid,))]
    for r in rows:
        if r["target"] != "phenoage_delta" and r["lo"] is not None: r["lo"] = max(0.0, r["lo"])       # a blood value cannot go below zero
    scored = [r for r in rows if r["actual"] is not None]
    return {"open": [r for r in rows if r["actual"] is None], "scored": scored,
            "hit_rate": round(100 * sum(r["inside"] for r in scored) / len(scored)) if scored else None}


def experiments(c, prof):
    out = []
    for e in c.execute("SELECT * FROM experiments WHERE profile=? ORDER BY start DESC", (prof["id"],)).fetchall():
        s = db.series(c, prof["id"], e["metric"])
        r = stats.before_after(s, e["start"], e["end"], e["baseline_days"], e["direction"]) if s else {"verdict": "not enough data", "why": "no data for this measure"}
        c.execute("UPDATE experiments SET result=?, analyzed=strftime('%s','now') WHERE id=?", (json.dumps(r), e["id"]))
        out.append({**{k: e[k] for k in ("id", "name", "hypothesis", "metric", "direction", "start", "end", "baseline_days", "registered")},
                    "label": METRICS.get(e["metric"], (e["metric"],))[0], "result": r})
    c.commit(); return out


def checks(c, prof, blood_items, body_items):
    out = []
    n = c.execute("SELECT COUNT(*) FROM labs WHERE profile=? AND status='review'", (prof["id"],)).fetchone()[0]
    if n: out.append(f"{n} lab value(s) look wrong and are held back for review (Data tab).")
    if not prof["dob"]: out.append("No date of birth set, so biological age cannot be computed.")
    if blood_items:
        last = max(b["latest_day"] for b in blood_items); age_d = (date.today() - D(last)).days
        if age_d > 270: out.append(f"The most recent blood draw is {age_d // 30} months old ({last}).")
    for b in body_items:
        gap = (date.today() - D(b["to"])).days
        if b["key"] in ("steps", "sleep_h", "rhr") and gap > 14: out.append(f"{b['label']}: no data for {gap} days (last {b['to']}).")
    return out


def summary(c, prof, with_discovery=True):
    b = blood(c, prof); bd = body(c, prof); ck = clocks.for_profile(c, prof)
    if ck["points"]:
        ck["trend"] = stats.trend([(p["day"], p["delta"]) for p in ck["points"]])
        last = ck["points"][-1]; ck["sensitivity"] = clocks.sensitivity(last["inputs"], last["age"])
    return {"profile": {k: prof[k] for k in ("id", "name", "dob", "sex", "maintenance_kcal")},
            "coverage": {"draws": len({d for x in b for d, _ in x["series"]}), "markers": len(b),
                         "first_draw": min((x["first_day"] for x in b), default=None), "last_draw": max((x["latest_day"] for x in b), default=None),
                         "daily_metrics": len(bd), "daily_from": min((x["from"] for x in bd), default=None), "daily_to": max((x["to"] for x in bd), default=None)},
            "clock": ck, "blood": b, "body": bd, "calories": calories(c, prof, bd), "daily_order": daily_order(c, prof),
            "experiments": experiments(c, prof), "forecasts": forecasts(c, prof, ck, b),
            "discoveries": discoveries(c, prof) if with_discovery else None, "checks": checks(c, prof, b, bd)}
