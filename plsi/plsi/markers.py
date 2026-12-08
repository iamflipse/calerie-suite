"""Blood markers: one canonical name and unit each, the names labs print for them, and unit conversions.
`better`: which way is generally healthier ("low", "high", or "range" = stay inside the reference range).
Reference ranges are typical adult lab ranges, for orientation only: a lab report's own range takes precedence."""
import re

# key: (label, canonical unit, ref_low, ref_high, better, plausible_min, plausible_max, [aliases])
M = {
 "glucose": ("Glucose (fasting)", "mg/dL", 70, 99, "range", 20, 600, ["glucose", "glucose, serum", "glucose fasting", "fasting glucose", "glucose, fasting", "glu"]),
 "hba1c": ("Hemoglobin A1c", "%", 4.0, 5.6, "low", 3, 18, ["hemoglobin a1c", "hba1c", "a1c", "hgb a1c", "glycohemoglobin", "glycated hemoglobin"]),
 "insulin": ("Insulin (fasting)", "uIU/mL", 2.0, 19.6, "low", 0.2, 400, ["insulin", "insulin, fasting", "fasting insulin", "insulin, intact"]),
 "albumin": ("Albumin", "g/dL", 3.6, 5.1, "high", 1, 7, ["albumin", "albumin, serum"]),
 "creatinine": ("Creatinine", "mg/dL", 0.6, 1.3, "range", 0.1, 20, ["creatinine", "creatinine, serum"]),
 "egfr": ("eGFR", "mL/min/1.73m2", 60, 130, "high", 3, 200, ["egfr", "egfr non-afr. american", "egfr if nonafricn am", "estimated gfr", "glomerular filtration rate"]),
 "bun": ("BUN", "mg/dL", 7, 25, "range", 1, 200, ["bun", "urea nitrogen (bun)", "urea nitrogen", "blood urea nitrogen"]),
 "crp": ("hs-CRP", "mg/L", 0, 1.0, "low", 0.01, 300, ["hs-crp", "hs crp", "hscrp", "c-reactive protein, cardiac", "c-reactive protein", "c reactive protein", "crp", "c-reactive protein, quant", "high sensitivity crp", "crp, high sensitivity"]),
 "alp": ("Alkaline phosphatase", "U/L", 35, 144, "range", 5, 2000, ["alkaline phosphatase", "alk phos", "alkaline phosphatase, s", "alp"]),
 "alt": ("ALT", "U/L", 7, 46, "low", 1, 5000, ["alt", "alt (sgpt)", "sgpt", "alanine aminotransferase"]),
 "ast": ("AST", "U/L", 10, 40, "low", 1, 5000, ["ast", "ast (sgot)", "sgot", "aspartate aminotransferase"]),
 "ggt": ("GGT", "U/L", 3, 70, "low", 1, 3000, ["ggt", "gamma-glutamyl transferase", "gamma gt", "gamma-glutamyltransferase"]),
 "bilirubin": ("Bilirubin, total", "mg/dL", 0.2, 1.2, "range", 0.05, 40, ["bilirubin, total", "total bilirubin", "bilirubin total", "bilirubin"]),
 "total_protein": ("Total protein", "g/dL", 6.1, 8.1, "range", 2, 12, ["protein, total", "total protein", "protein, total, serum"]),
 "globulin": ("Globulin", "g/dL", 1.9, 3.7, "range", 0.5, 8, ["globulin", "globulin, total"]),
 "sodium": ("Sodium", "mmol/L", 135, 146, "range", 100, 180, ["sodium", "sodium, serum"]),
 "potassium": ("Potassium", "mmol/L", 3.5, 5.3, "range", 1.5, 9, ["potassium", "potassium, serum"]),
 "chloride": ("Chloride", "mmol/L", 98, 110, "range", 60, 140, ["chloride", "chloride, serum"]),
 "co2": ("Carbon dioxide", "mmol/L", 20, 32, "range", 5, 50, ["carbon dioxide", "co2", "carbon dioxide, total", "bicarbonate"]),
 "calcium": ("Calcium", "mg/dL", 8.6, 10.3, "range", 4, 16, ["calcium", "calcium, serum"]),
 "magnesium": ("Magnesium", "mg/dL", 1.5, 2.5, "range", 0.5, 6, ["magnesium", "magnesium, serum", "magnesium, rbc"]),
 "uric_acid": ("Uric acid", "mg/dL", 2.5, 7.0, "range", 0.5, 20, ["uric acid", "uric acid, serum"]),
 "chol": ("Total cholesterol", "mg/dL", 100, 199, "low", 40, 700, ["cholesterol, total", "total cholesterol", "cholesterol"]),
 "ldl": ("LDL cholesterol", "mg/dL", 0, 99, "low", 5, 500, ["ldl cholesterol", "ldl-cholesterol", "ldl chol calc (nih)", "ldl cholesterol calc", "ldl-c", "ldl chol calc", "ldl"]),
 "hdl": ("HDL cholesterol", "mg/dL", 40, 100, "high", 5, 200, ["hdl cholesterol", "hdl-cholesterol", "hdl-c", "hdl"]),
 "trig": ("Triglycerides", "mg/dL", 0, 149, "low", 10, 5000, ["triglycerides", "triglyceride"]),
 "apob": ("ApoB", "mg/dL", 0, 90, "low", 10, 300, ["apolipoprotein b", "apob", "apo b"]),
 "lpa": ("Lp(a)", "nmol/L", 0, 75, "low", 1, 800, ["lipoprotein (a)", "lipoprotein(a)", "lp(a)"]),
 "wbc": ("White blood cells", "10^3/uL", 3.8, 10.8, "range", 0.5, 100, ["wbc", "white blood cell count", "white blood cells", "white blood cell"]),
 "rbc": ("Red blood cells", "10^6/uL", 4.2, 5.8, "range", 1.5, 9, ["rbc", "red blood cell count", "red blood cells"]),
 "hemoglobin": ("Hemoglobin", "g/dL", 13.2, 17.1, "range", 4, 25, ["hemoglobin", "hgb"]),
 "hematocrit": ("Hematocrit", "%", 38.5, 50.0, "range", 12, 70, ["hematocrit", "hct"]),
 "mcv": ("MCV", "fL", 80, 100, "range", 50, 140, ["mcv", "mean corpuscular volume", "mean cell volume"]),
 "mch": ("MCH", "pg", 27, 33, "range", 15, 45, ["mch"]),
 "mchc": ("MCHC", "g/dL", 32, 36, "range", 25, 40, ["mchc"]),
 "rdw": ("RDW", "%", 11.0, 15.0, "low", 8, 30, ["rdw", "rdw-cv", "red cell distribution width"]),
 "platelets": ("Platelets", "10^3/uL", 140, 400, "range", 10, 1500, ["platelet count", "platelets", "plt"]),
 "lymph_pct": ("Lymphocytes %", "%", 15, 49, "range", 1, 95, ["lymphocytes", "lymphs", "lymphocyte %", "lymphocytes %", "lymphs %", "lymphocyte"]),
 "lymph_abs": ("Lymphocytes (absolute)", "10^3/uL", 0.85, 3.9, "range", 0.05, 50, ["absolute lymphocytes", "lymphs (absolute)", "lymphocytes (absolute)", "lymphocytes absolute", "lymph abs"]),
 "neut_pct": ("Neutrophils %", "%", 38, 80, "range", 1, 99, ["neutrophils", "neutrophil %", "neutrophils %", "segmented neutrophils"]),
 "neut_abs": ("Neutrophils (absolute)", "10^3/uL", 1.5, 7.8, "range", 0.05, 80, ["absolute neutrophils", "neutrophils (absolute)", "neutrophils absolute"]),
 "tsh": ("TSH", "mIU/L", 0.4, 4.5, "range", 0.005, 150, ["tsh", "thyroid stimulating hormone", "tsh, 3rd generation"]),
 "ft4": ("Free T4", "ng/dL", 0.8, 1.8, "range", 0.1, 8, ["t4, free", "free t4", "t4 free", "thyroxine, free"]),
 "ft3": ("Free T3", "pg/mL", 2.3, 4.2, "range", 0.5, 30, ["t3, free", "free t3", "t3 free", "triiodothyronine, free"]),
 "vitd": ("Vitamin D, 25-OH", "ng/mL", 30, 100, "range", 3, 300, ["vitamin d, 25-hydroxy", "vitamin d, 25-oh, total", "vitamin d 25-hydroxy", "25-hydroxy vitamin d", "vitamin d,25-oh,total,ia", "vitamin d"]),
 "b12": ("Vitamin B12", "pg/mL", 200, 1100, "range", 50, 6000, ["vitamin b12", "b12", "cobalamin"]),
 "folate": ("Folate", "ng/mL", 5.4, 40, "high", 0.5, 60, ["folate", "folate, serum", "folic acid"]),
 "ferritin": ("Ferritin", "ng/mL", 38, 380, "range", 1, 10000, ["ferritin", "ferritin, serum"]),
 "iron": ("Iron", "ug/dL", 50, 180, "range", 5, 600, ["iron", "iron, total", "iron, serum"]),
 "homocysteine": ("Homocysteine", "umol/L", 0, 10.4, "low", 1, 200, ["homocysteine", "homocyst(e)ine"]),
 "testosterone": ("Testosterone, total", "ng/dL", 250, 1100, "range", 2, 3000, ["testosterone, total", "testosterone total", "testosterone, total, ms", "testosterone"]),
 "free_t": ("Testosterone, free", "pg/mL", 35, 155, "range", 0.1, 500, ["testosterone, free", "free testosterone", "free testosterone(direct)"]),
 "shbg": ("SHBG", "nmol/L", 10, 50, "range", 2, 300, ["sex hormone binding globulin", "shbg", "sex horm binding glob, serum"]),
 "estradiol": ("Estradiol", "pg/mL", 0, 39, "range", 1, 5000, ["estradiol"]),
 "dheas": ("DHEA-S", "ug/dL", 70, 495, "range", 5, 1500, ["dhea sulfate", "dhea-s", "dhea-sulfate", "dheas"]),
 "cortisol": ("Cortisol (AM)", "ug/dL", 4, 22, "range", 0.2, 100, ["cortisol", "cortisol, total", "cortisol - am", "cortisol, a.m."]),
 "igf1": ("IGF-1", "ng/mL", 50, 317, "range", 5, 1500, ["igf-1", "igf 1", "igf-i", "insulin-like growth factor i", "igf-1, lc/ms"]),
 "psa": ("PSA, total", "ng/mL", 0, 4.0, "low", 0.01, 1000, ["psa, total", "psa", "prostate specific ag", "prostate-specific ag", "prostate specific antigen"]),
 "nad": ("NAD (intracellular)", "uM", 40, 100, "range", 1, 400, ["nad", "nad+", "intracellular nad", "icnad", "nad level"]),
 "omega3": ("Omega-3 index", "%", 8, 12, "high", 1, 20, ["omega-3 index", "omega 3 index", "omegacheck"]),
}

# unit conversions INTO the canonical unit: (marker, from_unit_normalized) -> factor
_F = {
 ("glucose", "mmol/l"): 18.016, ("albumin", "g/l"): 0.1, ("creatinine", "umol/l"): 1 / 88.4, ("creatinine", "µmol/l"): 1 / 88.4,
 ("crp", "mg/dl"): 10.0, ("chol", "mmol/l"): 38.67, ("ldl", "mmol/l"): 38.67, ("hdl", "mmol/l"): 38.67, ("trig", "mmol/l"): 88.57,
 ("vitd", "nmol/l"): 1 / 2.496, ("b12", "pmol/l"): 1 / 0.738, ("testosterone", "nmol/l"): 28.84, ("bun", "mmol/l"): 2.801,
 ("uric_acid", "umol/l"): 1 / 59.48, ("calcium", "mmol/l"): 4.008, ("hemoglobin", "g/l"): 0.1, ("total_protein", "g/l"): 0.1,
 ("globulin", "g/l"): 0.1, ("bilirubin", "umol/l"): 1 / 17.1, ("lpa", "mg/dl"): 2.15, ("insulin", "pmol/l"): 1 / 6.945,
 ("ferritin", "ug/l"): 1.0, ("magnesium", "mmol/l"): 2.431, ("hba1c", "mmol/mol"): None,  # needs the IFCC formula
 ("hematocrit", "l/l"): 100.0, ("iron", "umol/l"): 5.585, ("homocysteine", "mg/l"): 7.397, ("estradiol", "pmol/l"): 1 / 3.671,
}
_SAME = {"x10e3/ul": "10^3/ul", "thousand/ul": "10^3/ul", "k/ul": "10^3/ul", "10*3/ul": "10^3/ul", "x10^3/ul": "10^3/ul", "10e3/ul": "10^3/ul",
         "x10e6/ul": "10^6/ul", "million/ul": "10^6/ul", "m/ul": "10^6/ul", "10*6/ul": "10^6/ul", "x10^6/ul": "10^6/ul",
         "iu/l": "u/l", "mcg/dl": "ug/dl", "µg/dl": "ug/dl", "mcg/l": "ug/l", "µiu/ml": "uiu/ml", "miu/ml": "uiu/ml", "mu/l": "uiu/ml",
         "uiu/l": "miu/l", "µmol/l": "umol/l", "mcmol/l": "umol/l", "meq/l": "mmol/l", "percent": "%", "% of total hgb": "%",
         "ml/min/1.73": "ml/min/1.73m2", "ml/min/1.73m²": "ml/min/1.73m2", "µm": "um"}


def norm_unit(u):
    u = (u or "").strip().lower().replace(" ", "")
    return _SAME.get(u, u)


def convert(marker, value, unit):
    """-> (value in canonical unit, canonical unit, note or None). Unknown units are kept and flagged."""
    canon = M[marker][1]
    u = norm_unit(unit)
    if not u or u == norm_unit(canon):
        return value, canon, None
    if marker == "hba1c" and u == "mmol/mol":
        return round(value / 10.929 + 2.15, 2), canon, "converted from mmol/mol (IFCC)"
    f = _F.get((marker, u))
    if f:
        return round(value * f, 4), canon, f"converted from {unit}"
    return value, canon, f"unit '{unit}' not recognised for {M[marker][0]}: check it"


_ALIAS = sorted(((a, k) for k, v in M.items() for a in v[7]), key=lambda x: -len(x[0]))
_clean = lambda s: re.sub(r"\s+", " ", re.sub(r"[^a-z0-9%()+,\.\- ]", " ", (s or "").lower())).strip()


def match(name):
    """A printed test name -> marker key, or None. Exact first, then the longest alias the name starts with."""
    n = _clean(name)
    if not n: return None
    for a, k in _ALIAS:
        if n == a: return k
    for a, k in _ALIAS:
        if len(a) >= 3 and re.match(re.escape(a) + r"(\b|[ ,(])", n): return k
    return None


def flag(marker, value):
    lo, hi = M[marker][2], M[marker][3]
    return "low" if value < lo else "high" if value > hi else "in range"


def plausible(marker, value):
    return M[marker][5] <= value <= M[marker][6]
