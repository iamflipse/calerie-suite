"""PhenoAge (Levine et al. 2018, Aging 10:573): a blood-based estimate of biological age from nine routine markers
and chronological age. Constants are the full-precision ones in the BioAge R package (Kwon & Belsky),
phenoage_calc.R, `orig = TRUE`. Inputs here are in US lab units and are converted to the paper's units."""
import math
from datetime import date

NEEDED = ["albumin", "creatinine", "glucose", "crp", "lymph_pct", "mcv", "rdw", "alp", "wbc"]


def phenoage(albumin, creatinine, glucose, crp, lymph_pct, mcv, rdw, alp, wbc, age):
    """albumin g/dL, creatinine mg/dL, glucose mg/dL, crp mg/L (hs-CRP), lymph_pct %, mcv fL, rdw %, alp U/L,
    wbc 10^3/uL, age years. Returns (phenoage years, 10-year mortality score)."""
    lncrp = math.log(max(crp, 0.01) / 10.0)          # mg/L -> mg/dL, natural log
    xb = (-19.90667 - 0.03359355 * (albumin * 10) + 0.009506491 * (creatinine * 88.4)
          + 0.1953192 * (glucose / 18.016) + 0.09536762 * lncrp - 0.01199984 * lymph_pct
          + 0.02676401 * mcv + 0.3306156 * rdw + 0.001868778 * alp + 0.05542406 * wbc + 0.08035356 * age)
    m = 1 - math.exp((-1.51714 * math.exp(xb)) / 0.007692696)
    m = min(max(m, 1e-12), 1 - 1e-12)
    pa = math.log(-0.0055305 * math.log(1 - m)) / 0.090165 + 141.50225
    return pa, m


def age_on(dob, day):
    d0, d1 = date.fromisoformat(dob), date.fromisoformat(day)
    return (d1 - d0).days / 365.2425


def for_profile(c, prof):
    """PhenoAge for every draw day that has all nine markers (a marker measured within 14 days of the draw counts).
    Lymphocyte % is derived from absolute lymphocytes / WBC when only those are present."""
    from . import db
    if not prof["dob"]:
        return {"points": [], "missing": ["date of birth (set it in the profile)"]}
    ser = {k: dict(db.lab_series(c, prof["id"], k)) for k in NEEDED + ["lymph_abs"]}
    days = sorted(set().union(*[set(v) for v in ser.values()]))

    def near(marker, day):
        if day in ser[marker]: return ser[marker][day]
        d = date.fromisoformat(day)
        cand = [(abs((date.fromisoformat(x) - d).days), v) for x, v in ser[marker].items()]
        cand = [x for x in cand if x[0] <= 14]
        return min(cand)[1] if cand else None

    pts, seen, missing_latest = [], set(), []
    for day in days:
        vals = {k: near(k, day) for k in NEEDED}
        if vals["lymph_pct"] is None:
            la, w = near("lymph_abs", day), vals["wbc"]
            if la is not None and w: vals["lymph_pct"] = 100.0 * la / w
        miss = [k for k, v in vals.items() if v is None]
        if miss:
            missing_latest = miss; continue
        key = tuple(round(v, 4) for v in vals.values())
        if key in seen: continue          # the same panel seen from a neighbouring day
        seen.add(key); missing_latest = []
        age = age_on(prof["dob"], day)
        pa, m = phenoage(age=age, **vals)
        pts.append({"day": day, "age": round(age, 2), "phenoage": round(pa, 2), "delta": round(pa - age, 2),
                    "mortality10": round(m, 5), "inputs": {k: round(v, 3) for k, v in vals.items()}})
    return {"points": pts, "missing": missing_latest}


def sensitivity(inputs, age):
    """How many years PhenoAge would change if each marker moved by a realistic step in the healthier direction."""
    step = {"albumin": +0.2, "creatinine": -0.1, "glucose": -5, "crp": None, "lymph_pct": +3, "mcv": -2, "rdw": -0.5, "alp": -10, "wbc": -0.5}
    base, _ = phenoage(age=age, **inputs)
    out = []
    for k, s in step.items():
        x = dict(inputs)
        if k == "crp":
            x[k] = inputs[k] / 2; label = "halved"
        else:
            x[k] = inputs[k] + s; label = f"{s:+g}"
        pa, _ = phenoage(age=age, **x)
        out.append({"marker": k, "change": label, "years": round(pa - base, 2)})
    return sorted(out, key=lambda r: r["years"])
